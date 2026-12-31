"""comms' tools, served and given: each wrapper gives them to an agent that asks for them
(`--comms-tools`), whose shell can't send, or about which that can't be told, and to no
other. A launch without them sends from its shell: no token, no server, no `mcp__comms__`
rule, the shell form of the start text. Not served, a launch carries no tools, whatever
it asks. No launch that can send without the tools ends up unable to send.

Saved settings are the made-up home's and project's only (the fence's home, `tmp_path`).
"""

from __future__ import annotations

import functools
import json
import os
import shlex
from pathlib import Path

import pytest
from moxi_dev.testing import console_script

import moxi_turns
from moxi_comms import context
from moxi_comms.adapters import (acp_wrapper, codex_wrapper, opencode_wrapper, pi_wrapper,
                                 session, shell_send)
from moxi_comms.adapters.session import COMMS_TOOLS_FLAG
from moxi_comms.constants import COMMS_TOOLS_WRAPPERS
from moxi_comms.mcp import tokens
from needs_launcher import reads_saved_settings

pytestmark = reads_saved_settings

NAME = "worker"
SID = "5e55a1d0-0000-4000-8000-0000000000c1"
URL = "http://127.0.0.1:18450/mcp"
OFF_WHY = "comms' daemon isn't running"
PAIR = ("MOXI_COMMS_MCP_TOKEN", "MOXI_COMMS_MCP_URL")
FULL = "/opt/tools/bin/moxi"
SPACED = "/opt/my tools/bin/moxi"
ACCEPT = ["--permission-mode", "acceptEdits"]
#: `acceptEdits` with the scratch folder, beside the project, among its folders.
MODE = [*ACCEPT, "--add-dir=../scratch"]
BYPASS = ["--permission-mode", "bypassPermissions"]


def served(url=URL):
    return lambda *_a, **_k: (url, "")


def not_served():
    return lambda *_a, **_k: (None, OFF_WHY)


@pytest.fixture
def project(tmp_path, monkeypatch) -> Path:
    """The working folder, with the launcher's scratch folder stamped beside it."""
    found = tmp_path / "project"
    (found / ".git").mkdir(parents=True)
    (tmp_path / "scratch").mkdir()
    monkeypatch.setenv("MOXI_LAUNCHER_SCRATCH", str(tmp_path / "scratch"))
    monkeypatch.chdir(found)
    return found


def write_json(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


@pytest.fixture
def judged_as_linux(monkeypatch):
    """Whether a shell sends, judged as on Linux on every system: on Windows Claude Code's
    `acceptEdits` gives the tools."""
    monkeypatch.setattr(shell_send, "answer",
                        functools.partial(shell_send.answer, platform="linux"))


def comms_tool_words(words) -> list[str]:
    return [w for w in words if "mcp__comms__" in w or w.startswith("--mcp-config=")]


# ======================================================================== Claude Code

@pytest.fixture
def claude(monkeypatch, tmp_path, project):
    """The Claude wrapper run to its exec: (exit, what it launched, its printout)."""
    binary = console_script(tmp_path, "claude")
    seen = {}

    def launch(s, found, cmd, env, **_):
        seen.update(cmd=cmd, env=env)
        return 0

    monkeypatch.setattr(session, "launch", launch)

    def run(*passthrough, endpoint=None, own=(), command=FULL, dry_run=False, capsys):
        monkeypatch.setattr(session, "tools_endpoint", endpoint or served())
        if command is not None:
            monkeypatch.setattr(session, "_claude_comms", lambda *a, **k: context.comms_command(
                command, context.POSIX, None))
        argv = ["--name", NAME, "--claude", str(binary), "--session-id", SID, *own]
        argv += ["--dry-run"] if dry_run else []
        code = session.main([*argv, "--", *passthrough])
        return code, dict(seen), capsys.readouterr()
    return run


def bash_rules(cmd) -> list[str]:
    return [w for w in cmd if w.startswith("--allowedTools=Bash(")]


def seven(command: str) -> list[str]:
    return [f"--allowedTools=Bash({command} {verb}:*)" for verb in (
        "send", "reply", "agents", "whoami", "history", "remove", "help")]


@pytest.mark.usefixtures("judged_as_linux")
def test_accept_edits_sends_from_the_shell_with_seven_rules_naming_the_full_path(
        claude, capsys):
    code, seen, out = claude(*MODE, capsys=capsys)
    assert code == 0
    env, cmd = seen["env"], seen["cmd"]
    assert not set(PAIR) & set(env), "no token, no URL"
    assert comms_tool_words(cmd) == [], "no server, no mcp__comms__ rule"
    assert context.layer_one_form(env) is None, "the shell form of the start text"
    assert bash_rules(cmd) == seven(f"{FULL} comms")
    assert env["MOXI_COMMS_COMMAND"] == f"{FULL} comms"
    assert ("  tools      none: the agent sends from its shell (Claude Code's mode "
            "acceptEdits runs it); --comms-tools gives it them") in out.out


@pytest.mark.usefixtures("judged_as_linux")
def test_accept_edits_with_the_bare_command_names_it_bare(claude, capsys, monkeypatch):
    monkeypatch.setattr(session, "_claude_comms", lambda *a, **k: context.CommsCommand(
        context.BARE_COMMS, context.SAME))
    _code, seen, _out = claude(*MODE, command=None, capsys=capsys)
    assert bash_rules(seen["cmd"]) == seven("moxi comms")


@pytest.mark.usefixtures("judged_as_linux")
def test_a_full_path_with_a_space_gives_the_tools(claude, capsys):
    _code, seen, out = claude(*MODE, command=SPACED, capsys=capsys)
    assert seen["env"]["MOXI_COMMS_MCP_URL"] == URL
    assert bash_rules(seen["cmd"]) == []
    assert "mcp__comms__send" in " ".join(seen["cmd"])
    (line,) = [ln for ln in out.out.splitlines() if ln.startswith("  tools")]
    assert line.startswith(f"  tools      {URL} (token in MOXI_COMMS_MCP_TOKEN, minted at "
                           "launch) (")
    assert "quot" in line, line


def test_bypass_sends_from_the_shell_with_no_rules(claude, capsys):
    _code, seen, _out = claude(*BYPASS, capsys=capsys)
    assert not set(PAIR) & set(seen["env"])
    assert bash_rules(seen["cmd"]) == [] and comms_tool_words(seen["cmd"]) == []


@pytest.mark.parametrize("flags", [[], ["--permission-mode", "default"],
                                   ["--permission-mode", "plan"]],
                         ids=["no-mode", "default", "plan"])
def test_a_mode_that_asks_before_a_shell_command_gives_the_server_and_rules(
        claude, capsys, flags):
    _code, seen, out = claude(*flags, capsys=capsys)
    env, cmd = seen["env"], seen["cmd"]
    assert len(env["MOXI_COMMS_MCP_TOKEN"]) >= 43 and env["MOXI_COMMS_MCP_URL"] == URL
    assert [w for w in cmd if w.startswith("--mcp-config=")]
    assert [w for w in cmd if w == "--allowedTools=mcp__comms__send"]
    assert bash_rules(cmd) == []
    assert context.layer_one_form(env) == context.TOOLS
    assert "asks before a shell command)" in out.out


def test_comms_tools_gives_them_where_the_shell_sends(claude, capsys):
    _code, seen, out = claude(*BYPASS, own=[COMMS_TOOLS_FLAG], capsys=capsys)
    assert seen["env"]["MOXI_COMMS_MCP_URL"] == URL
    assert f"  tools      {URL} (token in MOXI_COMMS_MCP_TOKEN, minted at launch) " \
           "(asked for)" in out.out


@pytest.mark.parametrize("own", [[], [COMMS_TOOLS_FLAG]], ids=["plain", "asked"])
@pytest.mark.parametrize("flags", [[], MODE, BYPASS], ids=["default", "accept", "bypass"])
def test_not_served_a_launch_carries_no_tools_whatever_it_asks(claude, capsys, monkeypatch, own, flags):
    monkeypatch.setattr(tokens, "mint", lambda: pytest.fail("nothing is minted"))
    _code, seen, out = claude(*flags, own=own, endpoint=not_served(), capsys=capsys)
    assert not set(PAIR) & set(seen["env"])
    assert bash_rules(seen["cmd"]) == [] and comms_tool_words(seen["cmd"]) == []
    assert "  tools " not in out.out
    assert ("moxi-comms-claude: comms' tools are off for this session: comms' daemon "
            "isn't running; `moxi comms send` still works") in out.err


@pytest.mark.usefixtures("judged_as_linux")
def test_a_projects_own_file_that_asks_gives_the_tools_there_only(claude, capsys, project,
                                                                  tmp_path, monkeypatch):
    write_json(project / ".claude" / "settings.json",
               {"permissions": {"ask": ["Bash"]}})
    _code, seen, _out = claude(*MODE, capsys=capsys)
    assert seen["env"]["MOXI_COMMS_MCP_URL"] == URL
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    monkeypatch.chdir(other)
    _code, seen, _out = claude(*MODE, capsys=capsys)
    assert not set(PAIR) & set(seen["env"])


@pytest.mark.usefixtures("judged_as_linux")
def test_a_dry_run_says_what_the_launch_would_do_and_mints_nothing(claude, capsys,
                                                                    monkeypatch):
    monkeypatch.setattr(tokens, "mint", lambda: pytest.fail("a dry run mints nothing"))
    code, seen, out = claude(*MODE, dry_run=True, capsys=capsys)
    assert code == 0 and "env" not in seen
    (line,) = [ln for ln in out.out.splitlines() if ln.startswith("  launch")]
    assert f"--allowedTools=Bash({FULL} comms send:*)" in line
    assert "mcp" not in line
    assert "  tools      none: the agent sends from its shell" in out.out


def test_a_launch_naming_its_own_server_list_keeps_comms_out_where_given(claude, capsys):
    _code, seen, _out = claude("--strict-mcp-config", capsys=capsys)
    assert seen["env"]["MOXI_COMMS_MCP_URL"] == URL


# ============================================================================== Codex

def codex_plan(*argv, cwd, endpoint=None):
    args = codex_wrapper.build_parser().parse_args(["--name", NAME, *argv])
    return codex_wrapper.plan(args, cwd=str(cwd), endpoint=endpoint or served())


def network(launch) -> bool | None:
    options = codex_wrapper.launch_args(["--cwd", launch.cwd, *launch.flags])["options"]
    return options.get("config", {}).get("sandbox_workspace_write", {}).get(
        "network_access")


def test_a_codex_launch_naming_no_network_has_it_off_and_the_tools(project):
    launch = codex_plan(cwd=project)
    assert network(launch) is False
    assert launch.gives_tools and launch.given_url == URL
    (line,) = launch.tools_lines()
    assert line.endswith("(its sandbox has the network off)")


def test_a_codex_launch_with_full_access_sends_from_its_shell(project):
    launch = codex_plan("--sandbox", "danger-full-access", cwd=project)
    assert not launch.gives_tools and launch.given_url is None
    (line,) = launch.tools_lines()
    assert line.startswith("  tools      none: the agent sends from its shell (")
    env = launch.env({"PATH": "/bin"})
    assert not set(PAIR) & set(env)
    assert env["MOXI_COMMS_COMMAND"] == launch.comms_path
    assert "MOXI_COMMS_SHELL_REACH" not in env


@pytest.mark.usefixtures("judged_as_linux")
@pytest.mark.parametrize("layer", ["launch-trusted-project", "system"])
def test_codex_reaches_the_config_layers_the_host_loads(project, tmp_path, layer):
    flags = ["--sandbox", "danger-full-access"]
    if layer == "launch-trusted-project":
        config = project / ".codex/config.toml"
        trust = json.dumps(str(project))
        flags += ["--option", f'projects.{trust}.trust_level="trusted"']
    else:
        config = tmp_path / "administrator/codex/config.toml"
    assert not codex_plan(*flags, cwd=project).gives_tools
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("[shell_environment_policy]\ninherit = 'core'\n", encoding="utf-8")
    launch = codex_plan(*flags, cwd=project)
    assert launch.given_url == URL
    assert str(config) in launch.tools_lines()[0]


@pytest.mark.usefixtures("judged_as_linux")
def test_codex_keeps_tools_if_its_shell_overrides_the_claim_socket(
        project, tmp_path, monkeypatch):
    monkeypatch.setenv("MOXI_LAUNCHER_SCRATCH", str(tmp_path))
    flags = ["--sandbox", "danger-full-access", "--option",
             f"shell_environment_policy.set.MOXI_LAUNCHER_SCRATCH={json.dumps(str(tmp_path))}"]
    assert not codex_plan(*flags, cwd=project).gives_tools
    launch = codex_plan(*flags, "--option",
                        'shell_environment_policy.set.MOXI_COMMS_CLAIM_SOCKET=""', cwd=project)
    assert launch.given_url == URL
    assert "MOXI_COMMS_CLAIM_SOCKET" in launch.tools_lines()[0]


def writable(*dirs) -> list[str]:
    return ["--option", "sandbox_workspace_write.writable_roots="
            + json.dumps([str(f) for f in dirs])]


@pytest.mark.usefixtures("codex_pipe_reachable")
def test_a_codex_launch_with_the_network_on_sends_from_its_shell(project):
    launch = codex_plan("--sandbox", "workspace-write", "--option",
                        "sandbox_workspace_write.network_access=true",
                        *writable(project.parent / "scratch"), cwd=project)
    assert network(launch) is True and not launch.gives_tools


def test_codex_comms_tools_gives_them_with_full_access(project):
    launch = codex_plan("--sandbox", "danger-full-access", COMMS_TOOLS_FLAG, cwd=project)
    assert launch.gives_tools
    assert launch.tools_lines()[0].endswith("(asked for)")


@pytest.mark.parametrize("argv", [
    [], ["--sandbox", "workspace-write"], ["--sandbox", "read-only"],
    ["--sandbox", "danger-full-access"],
    ["--sandbox", "workspace-write", "--option",
     "sandbox_workspace_write.network_access=true"],
    ["--permissions", "work"],
], ids=["none", "workspace", "read-only", "full", "network-on", "profile"])
def test_codex_thread_settings_go_by_served_alone(project, argv):
    """The thread parameters are those served alone decides, given or not: the network
    default is off where served, on where not, whatever the flag."""
    for asked in ([], [COMMS_TOOLS_FLAG]):
        on = codex_plan(*argv, *asked, cwd=project)
        off = codex_plan(*argv, *asked, cwd=project, endpoint=not_served())
        assert on.flags == codex_plan(*argv, cwd=project).flags
        assert off.flags == codex_plan(*argv, cwd=project, endpoint=not_served()).flags
        if argv in ([], ["--sandbox", "workspace-write"]):
            assert network(on) is False and network(off) is True


def test_codex_not_served_is_as_without_tools(project):
    for asked in ([], [COMMS_TOOLS_FLAG]):
        launch = codex_plan(*asked, cwd=project, endpoint=not_served())
        assert not launch.gives_tools and launch.tools_lines() == []
        env = launch.env({"PATH": "/bin"})
        assert not set(PAIR) & set(env) and "MOXI_COMMS_COMMAND" not in env


def test_a_codex_rule_forbidding_moxi_gives_the_tools_with_full_access(project):
    home = Path(os.environ["HOME"])
    rules = home / ".codex" / "rules" / "default.rules"
    rules.parent.mkdir(parents=True, exist_ok=True)
    rules.write_text('prefix_rule(pattern=["moxi", "comms"], decision="forbidden")\n',
                     encoding="utf-8")
    launch = codex_plan("--sandbox", "danger-full-access", cwd=project)
    assert launch.gives_tools


# =========================================================================== OpenCode

def opencode_plan(*argv, cwd, endpoint=None):
    args = opencode_wrapper.build_parser().parse_args(["--name", NAME, *argv])
    return opencode_wrapper.plan(args, cwd=str(cwd), endpoint=endpoint or served())


@pytest.fixture
def opencode_found(monkeypatch):
    """This install's command as turns' OpenCode shell lookup would classify it, with no
    `opencode` binary on the test's PATH to ask."""
    monkeypatch.setattr(opencode_wrapper, "_opencode_comms", lambda agent: context.comms_command(
        FULL, context.POSIX, None))


@pytest.fixture
def opencode_outside():
    """The person's own OpenCode settings let it write outside the project."""
    write_json(Path(os.environ["HOME"]) / ".config/opencode/opencode.json",
               {"permission": {"external_directory": "allow"}})


def test_no_opencode_to_ask_about_its_shell_gives_the_tools(project, monkeypatch):
    monkeypatch.setattr(opencode_wrapper, "_binary", lambda env: None)
    launch = opencode_plan(cwd=project)
    assert launch.comms_path is None and launch.gives_tools


@pytest.mark.usefixtures("opencode_found", "opencode_outside")
def test_opencode_with_no_rule_sends_from_its_shell(project):
    launch = opencode_plan(cwd=project)
    assert not launch.gives_tools
    assert launch.tools_lines()[0].startswith("  tools      none: the agent sends from")


@pytest.mark.usefixtures("opencode_found", "opencode_outside")
def test_an_opencode_project_file_that_asks_gives_the_tools_there_only(project, tmp_path):
    write_json(project / "opencode.json", {"permission": {"bash": "ask"}})
    assert opencode_plan(cwd=project).gives_tools
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    assert not opencode_plan(cwd=other).gives_tools


@pytest.mark.usefixtures("opencode_found", "opencode_outside")
def test_the_opencode_agent_the_launch_names_counts(project):
    write_json(project / "opencode.json",
               {"agent": {"careful": {"permission": {"bash": "ask"}}}})
    assert opencode_plan("--agent", "careful", cwd=project).gives_tools
    assert not opencode_plan(cwd=project).gives_tools
    assert opencode_plan("--agent", "unnamed", cwd=project).gives_tools, "can't tell"


@pytest.mark.usefixtures("opencode_found")
def test_opencode_comms_tools_and_not_served(project):
    assert opencode_plan(COMMS_TOOLS_FLAG, cwd=project).gives_tools
    for asked in ([], [COMMS_TOOLS_FLAG]):
        launch = opencode_plan(*asked, cwd=project, endpoint=not_served())
        assert not launch.gives_tools and launch.tools_lines() == []
        assert "MOXI_COMMS_COMMAND" not in launch.env({"PATH": "/bin"})


@pytest.mark.usefixtures("opencode_found")
def test_opencode_served_stamps_the_command_layer_one_names(project):
    launch = opencode_plan(cwd=project)
    assert launch.env({"PATH": "/bin"})["MOXI_COMMS_COMMAND"] == launch.comms_path


# ================================================================================= Pi

@pytest.fixture
def pi(monkeypatch, project, pi_shell_available):
    def run(*own, endpoint=None, capsys):
        monkeypatch.setattr(pi_wrapper, "tools_endpoint", endpoint or served())
        asked = []
        real = moxi_turns.launch_additions

        def additions(harness, **kw):
            asked.append(dict(kw["env"]))
            return real(harness, **kw)

        monkeypatch.setattr(moxi_turns, "launch_additions", additions)
        code = pi_wrapper.main(["--name", NAME, "--dry-run", *own])
        return code, asked, capsys.readouterr()
    return run


@pytest.mark.usefixtures("judged_as_linux")
def test_pi_sends_from_its_shell(pi, capsys):
    code, asked, out = pi(capsys=capsys)
    assert code == 0
    assert not set(PAIR) & set(asked[0])
    assert ("  tools      none: the agent sends from its shell (Pi asks before no "
            "command or write); --comms-tools gives it them") in out.out


@pytest.mark.usefixtures("judged_as_linux")
@pytest.mark.parametrize("settings", [{"shellPath": "missing-shell"},
                                     {"shellCommandPrefix": "exit 1"}])
def test_pi_keeps_tools_if_its_shell_settings_change_the_command(pi, project, capsys, settings):
    _code, asked, _out = pi(capsys=capsys)
    assert not set(PAIR) & set(asked[0])
    write_json(project / ".pi/settings.json", settings)
    code, asked, out = pi(capsys=capsys)
    assert code == 0
    assert asked[0]["MOXI_COMMS_MCP_URL"] == URL
    assert next(iter(settings)) in out.out


def test_a_pi_launch_whose_flags_take_its_shell_gets_the_tools(pi, capsys):
    _code, asked, out = pi("--", "--tools", "read", capsys=capsys)
    assert asked[0]["MOXI_COMMS_MCP_URL"] == URL
    assert "--tools picks its tools" in out.out


def test_pi_comms_tools_gives_them(pi, capsys):
    _code, asked, out = pi(COMMS_TOOLS_FLAG, capsys=capsys)
    assert asked[0]["MOXI_COMMS_MCP_URL"] == URL
    assert "(asked for)" in out.out


def test_pi_not_served_prints_no_tools_line(pi, capsys):
    _code, asked, out = pi(COMMS_TOOLS_FLAG, endpoint=not_served(), capsys=capsys)
    assert not set(PAIR) & set(asked[0])
    assert "  tools " not in out.out and "tools are off" in out.err


# ============================================================================ ACP host

def acp_plan(*argv, cwd, endpoint=None):
    args = acp_wrapper.build_parser().parse_args(
        ["--harness", "antigravity", "--name", NAME, "--cwd", str(cwd), *argv])
    return acp_wrapper.plan(args, check_profile=lambda _h, _m: None,
                            endpoint=endpoint or served())


def test_an_acp_host_launch_always_gets_the_tools(project):
    launch = acp_plan(cwd=project)
    assert launch.gives_tools
    assert launch.tools_lines()[0].endswith(f"({shell_send.ON_ACP_HOST.why})")
    assert acp_plan(COMMS_TOOLS_FLAG, cwd=project).tools_lines()[0].endswith("(asked for)")
    assert not acp_plan(cwd=project, endpoint=not_served()).gives_tools


def test_the_terminal_wrapper_takes_no_comms_tools_flag():
    assert COMMS_TOOLS_FLAG not in acp_wrapper.build_terminal_parser().format_help()


# ============================================================ the flag, every wrapper

PARSERS = {
    "acp": acp_wrapper.build_parser,
    "claude": session.build_parser,
    "codex": codex_wrapper.build_parser,
    "opencode": opencode_wrapper.build_parser,
    "pi": pi_wrapper.build_parser,
}


def test_the_wrappers_taking_the_flag_are_the_api_set():
    assert set(PARSERS) == set(COMMS_TOOLS_WRAPPERS)
    for name, parser in PARSERS.items():
        assert COMMS_TOOLS_FLAG in parser().format_help(), name


@pytest.mark.parametrize("wrapper", [codex_wrapper, opencode_wrapper],
                         ids=["codex", "opencode"])
def test_a_roster_launch_refuses_the_flag(wrapper, project):
    args = wrapper.build_parser().parse_args(["planner@proj-a", COMMS_TOOLS_FLAG])
    with pytest.raises(wrapper.Refused, match="--comms-tools: a roster launch"):
        wrapper.plan(args, cwd=str(project), endpoint=served())


# ===================================================== one table over every launch

CLAUDE_LAUNCHES = [[], MODE, ACCEPT, BYPASS, ["--permission-mode", "plan"],
                   ["--permission-mode", "dontAsk"], ["--dangerously-skip-permissions"],
                   [*MODE, "--settings", '{"sandbox": {"enabled": true}}'],
                   [*BYPASS, "--disallowedTools", "Bash"], [*MODE, "--tools", "Read"]]
CODEX_LAUNCHES = [[], ["--sandbox", "workspace-write"], ["--sandbox", "read-only"],
                  ["--sandbox", "danger-full-access"], ["--permissions", "work"],
                  ["--sandbox", "workspace-write", "--option",
                   "sandbox_workspace_write.network_access=true"]]
OPENCODE_LAUNCHES = [[], ["--agent", "plan"], ["--agent", "build"]]


def ways(*, tools: bool, shell: bool | None) -> set:
    """The ways a launch's agent sends: by comms' tools, by its shell."""
    return {way for way, there in (("tools", tools), ("shell", shell is True)) if there}


def table(project, *, endpoint) -> dict:
    """Each launch's ways to send, as the wrappers decide them."""
    rows = {}
    url = endpoint()[0]
    for flags in CLAUDE_LAUNCHES:
        answer = shell_send.answer(
            "claude", cwd=str(project), env=dict(os.environ), command=f"{FULL} comms",
            flags=flags)
        given = session.tools_given(url, asked=False, answer=answer)
        rows["claude " + shlex.join(flags)] = ways(
            tools=given, shell=None if given else url is None or answer.sends)
    for argv in CODEX_LAUNCHES:
        launch = codex_plan(*argv, cwd=project, endpoint=endpoint)
        rows["codex " + shlex.join(argv)] = ways(
            tools=launch.gives_tools,
            shell=None if launch.gives_tools else (
                not launch.shell_reach_off if url is None else launch.shell_answer.sends))
    for argv in OPENCODE_LAUNCHES:
        launch = opencode_plan(*argv, cwd=project, endpoint=endpoint)
        rows["opencode " + shlex.join(argv)] = ways(
            tools=launch.gives_tools,
            shell=None if launch.gives_tools else (
                url is None or launch.shell_answer.sends))
    acp = acp_plan(cwd=project, endpoint=endpoint)
    rows["acp"] = ways(tools=acp.gives_tools, shell=None if acp.gives_tools else True)
    return rows


@pytest.mark.usefixtures("judged_as_linux", "opencode_found")
def test_no_launch_goes_from_a_way_to_send_to_none(project):
    """Before, a served launch had the tools and one not served its shell. Now every
    served launch has the tools or a shell shown to send, and one not served is as
    before."""
    now_served = table(project, endpoint=served())
    now_not = table(project, endpoint=not_served())
    assert set(now_served) == set(now_not)
    for row, got in now_served.items():
        assert got, f"{row}: no way to send"
    for row, got in now_not.items():
        assert "tools" not in got, row
    assert now_served["claude " + shlex.join(MODE)] == {"shell"}
    assert now_served["claude " + shlex.join(ACCEPT)] == {"tools"}
    assert now_served["claude "] == {"tools"}
    assert now_served["codex "] == {"tools"}
    assert now_served["codex --sandbox danger-full-access"] == {"shell"}
    assert now_served["acp"] == {"tools"}


# ============================================== where each launch writes its words files

STAMP = "MOXI_COMMS_MESSAGE_FILE_DIR"
#: What a launch's agent sends with: comms' tools; its shell, a words file in the folder
#: comms names for it (`outside`) or in its working folder, as before (`cwd`).
TOOLS, OUTSIDE, CWD = "tools", "outside", "cwd"
OPEN = ["--sandbox", "workspace-write", "--option",
        "sandbox_workspace_write.network_access=true"]
FULL_ACCESS = ["--sandbox", "danger-full-access"]

#: One row for each launch: the harness, its words, what it sent with before where the
#: tools are served (`tools` or `shell`; not served it was the shell for all), then what it
#: sends with now, served and not, with the launcher's folder, which the launcher adds to
#: the launch where the harness has a row for it; with one inherited from another launch;
#: and with none.
PLACES = [
    ("claude", [], "tools", (TOOLS, CWD), (TOOLS, CWD), (TOOLS, CWD)),
    ("claude", ACCEPT, "shell", (OUTSIDE, OUTSIDE), (TOOLS, CWD), (TOOLS, CWD)),
    ("claude", BYPASS, "shell", (OUTSIDE,) * 2, (OUTSIDE,) * 2, (OUTSIDE,) * 2),
    ("codex", [], "tools", (TOOLS, OUTSIDE), (TOOLS, CWD), (TOOLS, CWD)),
    ("codex", OPEN, "shell", (OUTSIDE, OUTSIDE), (TOOLS, CWD), (TOOLS, CWD)),
    ("codex", ["--sandbox", "read-only"], "tools", (TOOLS, CWD), (TOOLS, CWD), (TOOLS, CWD)),
    ("codex", FULL_ACCESS, "shell", (OUTSIDE,) * 2, (OUTSIDE,) * 2, (OUTSIDE,) * 2),
    ("opencode", [], "shell", (TOOLS, CWD), (TOOLS, CWD), (TOOLS, CWD)),
    ("opencode-allows", [], "shell", (OUTSIDE,) * 2, (OUTSIDE,) * 2, (OUTSIDE,) * 2),
    ("pi", [], "shell", (OUTSIDE,) * 2, (OUTSIDE,) * 2, (OUTSIDE,) * 2),
    ("acp", [], "tools", (TOOLS, CWD), (TOOLS, CWD), (TOOLS, CWD)),
]


@pytest.mark.usefixtures("judged_as_linux", "opencode_found")
@pytest.mark.parametrize("is_served", [True, False], ids=["served", "not-served"])
@pytest.mark.parametrize("whose_dir", ["own", "inherited", "none"])
@pytest.mark.parametrize("harness, words, before, own, inherited, none", PLACES,
                         ids=[f"{r[0]}-{' '.join(r[1][:2]) or 'plain'}" for r in PLACES])
@pytest.mark.usefixtures("codex_pipe_reachable")
def test_each_launch_is_told_a_dir_it_writes_in(
        claude, pi, project, monkeypatch, capsys, request, harness, words, before, own,
        inherited, none, whose_dir, is_served):
    scratch = project.parent / "scratch"
    if whose_dir == "none":
        monkeypatch.delenv("MOXI_LAUNCHER_SCRATCH")
    monkeypatch.setenv(STAMP, "cwd")    # another session's, which no launch takes over
    gets_dir = whose_dir == "own"
    endpoint = served() if is_served else not_served()
    cmd = []
    if harness == "claude":
        added = [f"--add-dir={scratch}"] if gets_dir else []
        _code, seen, _out = claude(*words, *added, endpoint=endpoint, capsys=capsys)
        env, cmd = seen["env"], seen["cmd"]
    elif harness == "codex":
        added = writable(scratch) if gets_dir and "read-only" not in words else []
        launch = codex_plan(*words, *added, cwd=project, endpoint=endpoint)
    elif harness == "pi":
        _code, asked, _out = pi(endpoint=endpoint, capsys=capsys)
        env = asked[-1]
    elif harness == "acp":
        launch = acp_plan(cwd=project, endpoint=endpoint)
    else:
        if harness == "opencode-allows":
            request.getfixturevalue("opencode_outside")
        launch = opencode_plan(cwd=project, endpoint=endpoint)
    if harness in ("claude", "pi"):
        has_tools = "MOXI_COMMS_MCP_URL" in env
    else:
        env, has_tools = launch.env(), launch.gives_tools
    now = TOOLS if has_tools else CWD if env.get(STAMP) == "cwd" else OUTSIDE
    assert not (has_tools and STAMP in env)
    wanted = {"own": own, "inherited": inherited, "none": none}[whose_dir]
    assert now == wanted[0 if is_served else 1]
    # Nothing that sent before asks now: served, a launch has the tools or its shell; not
    # served, its shell, with a folder it writes in or the working folder as before.
    assert is_served or now != TOOLS
    # `moxi comms send` typed in the shell runs unasked wherever it did.
    ran_typed = is_served and before == "shell" and words == ACCEPT
    assert bash_rules(cmd) == (seven(f"{FULL} comms") if ran_typed else [])


@pytest.mark.usefixtures("judged_as_linux")
def test_the_launch_print_says_why_the_tools_are_given(claude, project, capsys):
    _code, _seen, out = claude(*ACCEPT, capsys=capsys)
    (line,) = [ln for ln in out.out.splitlines() if ln.startswith("  tools")]
    assert line.endswith(
        f"(it can't write a message file in {project.parent / 'scratch'} unasked)")


@pytest.mark.usefixtures("judged_as_linux")
def test_asked_for_tools_bring_no_allow_rules_as_before(claude, capsys):
    _code, seen, _out = claude(*ACCEPT, own=[COMMS_TOOLS_FLAG], capsys=capsys)
    assert bash_rules(seen["cmd"]) == []


def test_a_tool_in_its_own_terminal_keeps_the_working_dir(project):
    args = acp_wrapper.terminal_args(
        ["--harness", "antigravity", "--name", NAME, "--cwd", str(project), "--", "agy"])
    launch = acp_wrapper.plan(args, check_profile=lambda _h, _m: None,
                              endpoint=lambda *_a, **_k: pytest.fail("never asked"),
                              host=acp_wrapper.TERMINAL)
    assert launch.env()[STAMP] == "cwd"
