"""comms' tools in a launch: the wrappers mint the session's token and stamp it with the
URL the daemon answered, comms' contribution to turns' launch additions adds the server
when, and only when, a launch carries both, and the token's value is in no argv word, no
file and no line a launch prints.

Also here: the variables comms stamps for its tools are on its `SESSION_ENV`,
`INTERNAL_ENV` and the wrapper's scrub; the start text names the tools; and the Claude
wrapper binds a launcher's grant of session commands to the id it passes to `claude`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import PROC_WAIT_S, console_script, timed_slack
from conftest import LAUNCHES, wait_until, write_config

import moxi_turns
from moxi_comms import context, listener
from moxi_comms import module as announcement
from moxi_comms.adapters import codex_wrapper, session, shim_roster
from moxi_comms.mcp import additions as contributor
from moxi_comms.mcp import tokens

NAME = "launched"
SID = "5e55a1d0-0000-4000-8000-0000000000a1"
OTHER = "5e55a1d0-0000-4000-8000-0000000000a2"
URL = "http://127.0.0.1:18450/mcp"
#: A token value to look for: a real mint's shape, unlike any other word of a launch.
VALUE = "Tq9" + "x" * 37 + "Zk1"
STAMPS = ("MOXI_COMMS_MCP_TOKEN", "MOXI_COMMS_MCP_URL", "MOXI_COMMS_SHELL_REACH")


def request(env, harness="claude"):
    return moxi_turns.AdditionsRequest(harness, "/work", dict(env), None)


def pair(token=VALUE, url=URL) -> dict:
    return {"MOXI_COMMS_MCP_TOKEN": token, "MOXI_COMMS_MCP_URL": url}


def files_holding(value: str, *roots) -> list[Path]:
    found = []
    for root in roots:
        for path in Path(root).rglob("*"):
            try:
                if path.is_file() and not path.is_symlink() and value in path.read_text(
                        errors="ignore"):
                    found.append(path)
            except OSError:
                continue
    return found


def roots(tmp_path) -> list:
    return [tmp_path, os.environ["HOME"], os.environ["MOXI_COMMS_RUNTIME_DIR"],
            os.environ["CLAUDE_CONFIG_DIR"]]


# --------------------------------------------------------------------- the contributor

@pytest.mark.parametrize("env", [
    {}, {"MOXI_COMMS_MCP_TOKEN": VALUE}, {"MOXI_COMMS_MCP_URL": URL},
    pair(token=""), pair(url=""),
], ids=["neither", "token-only", "url-only", "empty-token", "empty-url"])
def test_the_contributor_adds_nothing_without_both_stamps(env):
    assert contributor.additions(request(env)) is None


def test_with_both_it_adds_the_server_at_the_stamped_url_and_six_claude_rules():
    from moxi_comms.mcp import tools as mcp_tools

    got = contributor.additions(request(pair()))
    assert got == moxi_turns.Contribution(
        mcp_servers={"comms": moxi_turns.McpServer(url=URL,
                                                   token_env="MOXI_COMMS_MCP_TOKEN")},
        tool_permissions={"claude": ("mcp__comms__send", "mcp__comms__reply",
                                     "mcp__comms__agents", "mcp__comms__whoami",
                                     "mcp__comms__history", "mcp__comms__remove")})
    assert contributor.TOOLS == mcp_tools.NAMES_OF_TOOLS, "the rules name the tools served"
    assert VALUE not in repr(got), "it never returns the value"


def test_the_url_is_the_stamped_one_whatever_comms_config_says():
    """The daemon read `[mcp]` at its start, and the stamp is its answer: the contributor
    reads neither key."""
    write_config(None, "[mcp]\nenabled = false\nport = 9999\n")
    got = contributor.additions(request(pair()))
    assert got.mcp_servers["comms"].url == URL


def test_the_entry_point_names_the_contributor():
    from importlib.metadata import entry_points

    (found,) = entry_points(group="moxi.turns.additions", name="comms")
    assert found.load() is contributor.additions


def launch_additions(harness, env, tmp_path):
    return moxi_turns.launch_additions(harness, cwd=tmp_path, env=env)


def test_through_turns_renderer_claude_gets_one_word_naming_the_variable(tmp_path):
    adds = launch_additions("claude", {**pair(), "PATH": "/bin"}, tmp_path)
    (word,) = [w for w in adds.argv if w.startswith("--mcp-config=")]
    config = json.loads(word.split("=", 1)[1])
    assert config == {"mcpServers": {"comms": {
        "type": "http", "url": URL,
        "headers": {"Authorization": "Bearer ${MOXI_COMMS_MCP_TOKEN}"}}}}
    rules = [w.split("=", 1)[1] for w in adds.argv if w.startswith("--allowedTools=")]
    assert rules == list(contributor.CLAUDE_RULES)
    assert not [n for n in adds.notes if "comms" in n], adds.notes


def test_through_turns_renderer_codex_and_opencode_name_the_variable(tmp_path):
    codex = launch_additions("codex", pair(), tmp_path)
    assert codex.options["config"]["mcp_servers"]["comms"] == {
        "url": URL, "bearer_token_env_var": "MOXI_COMMS_MCP_TOKEN",
        "default_tools_approval_mode": "approve"}
    assert codex.options["config"]["shell_environment_policy"] == {
        "filters": {"MOXI_COMMS_MCP_TOKEN": "exclude"}}
    assert codex.options["config"]["features"] == {"shell_snapshot": False}
    opencode = launch_additions("opencode", pair(), tmp_path)
    assert opencode.options["mcp"]["comms"] == {
        "type": "remote", "url": URL, "enabled": True,
        "headers": {"Authorization": "Bearer {env:MOXI_COMMS_MCP_TOKEN}"}}


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_the_value_is_in_no_argv_word_variable_option_note_or_file(harness, tmp_path):
    adds = launch_additions(harness, pair(), tmp_path)
    assert not [w for w in adds.argv if VALUE in w]
    assert not [v for v in adds.env.values() if VALUE in v]
    assert VALUE not in json.dumps(adds.options) and VALUE not in "".join(adds.notes)
    assert files_holding(VALUE, *roots(tmp_path)) == []


def test_a_launch_without_the_pair_gets_no_comms_entry(tmp_path):
    adds = launch_additions("claude", {"PATH": "/bin"}, tmp_path)
    assert not [w for w in adds.argv if "mcp" in w]
    assert not [n for n in adds.notes if "comms" in n], adds.notes


# ------------------------------------------------------------------- the env lists

def test_the_stamps_are_comms_session_and_internal_variables():
    """The tools' stamps, those for who may steer, the message files' and the operator's
    stamp beside them are what a launcher scrubs (`SESSION_ENV`)."""
    session_env = {*STAMPS, "MOXI_COMMS_STEERED_BY", "MOXI_COMMS_LEAD",
                   "MOXI_COMMS_MESSAGE_FILE_DIR", "MOXI_COMMS_OPERATOR"}
    assert set(announcement.SESSION_ENV) == session_env
    assert session_env <= set(announcement.INTERNAL_ENV)
    assert contributor.STAMPS == STAMPS
    from moxi import modules

    found = modules.load("comms")
    assert found.state == "present", found.reason
    assert set(found.session_env) == session_env


def test_the_wrapper_scrubs_each_inherited_stamp():
    assert set(STAMPS) <= set(session.INHERITED_COMMS_ENV)
    inherited = {**pair(), "MOXI_COMMS_SHELL_REACH": "off", "PATH": "/bin"}
    env = session.stamped_env(inherited, name="inner", global_=True)
    assert not set(STAMPS) & set(env) and env["PATH"] == "/bin"


# --------------------------------------------------------------------- the daemon's read

@pytest.fixture
def serving(rig):
    """The rig's daemon started again, serving comms' tools on a free loopback port."""
    from moxi_comms.daemon import Daemon

    rig.daemon.stop()
    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False,
                    serve_tools=True, mcp_port=0)
    rig.daemon = daemon
    return daemon.start()


def test_the_wrapper_reads_the_url_a_serving_daemon_answers(serving):
    url, why = session.tools_endpoint()
    assert (url, why) == (serving.mcp_url, "") and url.startswith("http://127.0.0.1:")


def test_a_daemon_that_serves_no_tools_says_why(rig):
    url, why = session.tools_endpoint()
    assert url is None and why.startswith("comms' daemon doesn't serve them")


def test_no_daemon_is_no_tools_at_once():
    assert session.tools_endpoint() == (None, "comms' daemon isn't running")


# ------------------------------------------------------------------ the Claude wrapper

@pytest.fixture
def launched(monkeypatch, tmp_path):
    """The wrapper run to its exec with turns' real additions: (main, the captures). Each
    `launch_additions` call's environment is kept too."""
    binary = console_script(tmp_path, "claude")
    seen = {"asked": []}
    real = moxi_turns.launch_additions

    def asked(harness, **kw):
        seen["asked"].append(dict(kw["env"]))
        return real(harness, **kw)

    def launch(s, found, cmd, env, *, prog="moxi-comms-claude", **_):
        seen.update(session=s, cmd=cmd, env=env)
        return 0

    monkeypatch.setattr(moxi_turns, "launch_additions", asked)
    monkeypatch.setattr(session, "launch", launch)

    def run(*passthrough, own=SID, dry_run=False):
        argv = ["--name", NAME, "--claude", str(binary)]
        argv += ["--session-id", own] if own else []
        argv += ["--dry-run"] if dry_run else []
        return session.main([*argv, "--", *passthrough]), seen
    return run


def served(monkeypatch, url=URL):
    monkeypatch.setattr(session, "tools_endpoint", lambda *a, **k: (url, ""))


def test_a_served_launch_mints_and_stamps_before_turns_is_asked(monkeypatch, launched,
                                                                capsys, tmp_path):
    served(monkeypatch)
    code, seen = launched("--model", "haiku")
    assert code == 0
    env = seen["env"]
    token = env["MOXI_COMMS_MCP_TOKEN"]
    assert len(token) >= 43 and env["MOXI_COMMS_MCP_URL"] == URL
    (asked,) = seen["asked"]
    assert asked["MOXI_COMMS_MCP_TOKEN"] == token and asked["MOXI_COMMS_MCP_URL"] == URL
    (word,) = [w for w in seen["cmd"] if w.startswith("--mcp-config=")]
    assert "${MOXI_COMMS_MCP_TOKEN}" in word
    assert not [w for w in seen["cmd"] if token in w], "never in argv"
    out = capsys.readouterr()
    assert token not in out.out and token not in out.err
    assert f"  tools      {URL} (token in MOXI_COMMS_MCP_TOKEN" in out.out
    assert files_holding(token, *roots(tmp_path)) == []


def test_two_launches_get_two_tokens(monkeypatch, launched):
    served(monkeypatch)
    first = launched()[1]["env"]["MOXI_COMMS_MCP_TOKEN"]
    second = launched(own=OTHER)[1]["env"]["MOXI_COMMS_MCP_TOKEN"]
    assert first != second


def test_a_dry_run_mints_nothing_and_shows_the_entry_naming_only_the_variable(
        monkeypatch, launched, capsys):
    served(monkeypatch)
    monkeypatch.setattr(tokens, "mint", lambda: pytest.fail("a dry run mints nothing"))
    code, seen = launched(dry_run=True)
    assert code == 0 and "env" not in seen, "nothing launched"
    (asked,) = seen["asked"]
    assert asked["MOXI_COMMS_MCP_TOKEN"] == session.MINTED_AT_LAUNCH
    out = capsys.readouterr().out
    (line,) = [ln for ln in out.splitlines() if ln.startswith("  launch")]
    assert '"Authorization":"Bearer ${MOXI_COMMS_MCP_TOKEN}"' in line
    assert URL in line and session.MINTED_AT_LAUNCH not in line


def test_a_launch_the_daemon_serves_no_tools_stamps_nothing_and_says_so(
        monkeypatch, launched, capsys):
    """A wrapper run inside a session (its token and URL inherited) whose daemon now
    serves no tools passes neither on: the inner session never sends as the outer."""
    for key, value in {**pair(), "MOXI_COMMS_SHELL_REACH": "off"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(session, "tools_endpoint",
                        lambda *a, **k: (None, "comms' daemon isn't running"))
    code, seen = launched()
    assert code == 0
    assert not set(STAMPS) & set(seen["env"]) and not set(STAMPS) & set(seen["asked"][0])
    assert not [w for w in seen["cmd"] if "mcp" in w]
    err = capsys.readouterr().err
    assert ("moxi-comms-claude: comms' tools are off for this session: comms' daemon "
            "isn't running; `moxi comms send` still works") in err


def test_a_launch_against_a_serving_daemon_carries_its_url(serving, launched):
    code, seen = launched()
    assert code == 0 and seen["env"]["MOXI_COMMS_MCP_URL"] == serving.mcp_url


# ------------------------------------------------------------- the grant, bound

def grant_of(seen) -> str | None:
    return seen["env"].get("MOXI_TURNS_COMMANDS")


def test_a_fresh_launch_binds_the_launchers_grant_to_the_id_it_names(monkeypatch,
                                                                     launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit,compact")
    code, seen = launched()
    assert code == 0
    assert grant_of(seen) == f"{SID}:exit,compact", "turns' bound form, its order"
    assert seen["cmd"][1:3] == ["--session-id", SID], "the id the grant is bound to"


@pytest.mark.parametrize("passthrough", [["--resume", SID], ["-r", SID.upper()]],
                         ids=["resume", "r-upper"])
def test_a_resume_binds_the_grant_to_the_id_it_resumes(monkeypatch, launched, passthrough):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    code, seen = launched(*passthrough, own=None)
    assert code == 0 and grant_of(seen) == f"{SID}:exit"
    assert seen["cmd"][-4:-2] == passthrough, "the resume passes through unchanged"


def test_a_fork_binds_the_grant_to_the_new_id_the_wrapper_names(monkeypatch, launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    code, seen = launched("--resume", SID, "--fork-session", own=None)
    assert code == 0
    named = seen["cmd"][seen["cmd"].index("--session-id") + 1]
    assert named != SID and grant_of(seen) == f"{named}:exit"


@pytest.mark.skipif(sys.platform == "win32",
                    reason="Windows: an unnamed resume is refused before anything starts, "
                           "since no pid there says which session is the launch's")
def test_an_unnamed_resume_keeps_the_grant_bare(monkeypatch, launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit")
    code, seen = launched("--continue", own=None)
    assert code == 0 and grant_of(seen) == "exit"


def test_a_grant_already_bound_passes_whole(monkeypatch, launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", f"{OTHER}:exit")
    code, seen = launched()
    assert code == 0 and grant_of(seen) == f"{OTHER}:exit"


def test_a_name_that_is_no_session_command_is_dropped_not_refused(monkeypatch, launched):
    monkeypatch.setenv("MOXI_TURNS_COMMANDS", "exit, bogus")
    code, seen = launched()
    assert code == 0 and grant_of(seen) == f"{SID}:exit"


def test_no_grant_stamps_none(launched):
    code, seen = launched()
    assert code == 0 and grant_of(seen) is None


# ------------------------------------------------------------------- the start text

def event(name, env, harness="claude"):
    return moxi_turns.SessionEvent(event=name, harness=harness, session_id="s-1",
                                   env=dict(env))


def session_env(**extra) -> dict:
    s = session.Session("ls-tools", name="reviewer", scope="proj-a", project="proj-a")
    s.write()
    return dict(s.env(), **extra)


#: What no tools form may teach: the CLI's send and reply verbs.
CLI_VERBS = ("moxi comms send", "moxi comms reply")


def test_with_the_pair_the_start_text_teaches_the_tools_and_names_the_cli_last(capsys):
    today = listener.answer(event("start", session_env()))
    text = listener.answer(event("start", session_env(**pair())))
    assert text.startswith(context.TOOLS_BLOCK)
    block, _, rest = text.partition("\n\n")
    assert not any(verb in block for verb in CLI_VERBS)
    assert "`moxi comms help <term>`" in block
    # The roster under the block is today's, and the CLI fallback with the path line
    # comes after it, last.
    roster = today.split("\n\n", 2)[2]
    comms = shim_roster.comms_command(session_env())
    assert text == (f"{context.TOOLS_BLOCK}\n\n{roster}\n\n{context.TOOLS_FALLBACK_LINE} "
                    f"{context.MOXI_COMMS_PATH_LINE.format(comms=comms)}")
    assert context.TOOLS_FALLBACK_LINE == ("If the comms tools are missing, run "
                                           "`moxi comms send` from your shell instead.")
    capsys.readouterr()


def test_without_the_pair_the_start_text_is_todays_byte_for_byte(capsys):
    env = session_env()
    text = listener.answer(event("start", env))
    comms = shim_roster.comms_command(env)
    head = (f"{context.CONTEXT_BLOCK}\n\n"
            f"{context.MOXI_COMMS_PATH_LINE.format(comms=comms)}\n\n")
    assert text.startswith(head) and context.TOOLS_FALLBACK_LINE not in text
    capsys.readouterr()


def test_a_shell_that_cant_reach_comms_gets_no_cli_and_no_path_line(capsys):
    env = session_env(**pair(), MOXI_COMMS_SHELL_REACH="off")
    text = listener.answer(event("start", env))
    assert text.startswith(context.TOOLS_BLOCK)
    assert text.endswith(f"\n\n{context.NO_SHELL_LINE}")
    assert context.NO_SHELL_LINE == ("This session's shell can't reach comms; the tools are "
                                     "the only way to send.")
    assert not any(verb in text for verb in CLI_VERBS)
    assert "Run every comms verb with" not in text
    capsys.readouterr()


@pytest.mark.parametrize("env,form", [
    ({}, None),
    ({"MOXI_COMMS_SHELL_REACH": "off"}, None),
    (pair(), context.TOOLS),
    ({**pair(), "MOXI_COMMS_SHELL_REACH": "on"}, context.TOOLS),
    ({**pair(), "MOXI_COMMS_SHELL_REACH": "off"}, context.TOOLS_ONLY),
    (pair(token=""), None),
])
def test_the_pair_and_the_reach_stamp_pick_the_form(env, form):
    assert context.layer_one_form(env) == form


def test_the_three_harnesses_read_one_text_in_each_form():
    from moxi_comms.adapters import codex as codex_adapter

    env = {"MOXI_COMMS_COMMAND": "/opt/moxi comms", "MOXI_COMMS_DIRECTORS": "lead"}
    for form_env in ({}, pair(), {**pair(), "MOXI_COMMS_SHELL_REACH": "off"}):
        form = context.layer_one_form(form_env)
        claude, _ = shim_roster.render_snapshot(None, env={**env, **form_env})
        assert codex_adapter.layer_one_text(None, "/opt/moxi comms",
                                            directors=("lead",),
                                            form=form) == claude
        assert claude.startswith(context.layer_one_block(("lead",), form))
        assert context.DIRECTOR_LINE in claude.split("\n\n")[0]


# ------------------------------------------------------------------- the Codex wrapper

def test_a_codex_dry_run_shows_the_tools_and_mints_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(codex_wrapper, "tools_endpoint", lambda *a, **k: (URL, ""))
    monkeypatch.setattr(tokens, "mint", lambda: pytest.fail("a dry run mints nothing"))
    assert codex_wrapper.main(["--name", "coder", "--dry-run"]) == 0
    out = capsys.readouterr()
    assert f"  tools      {URL} (token in MOXI_COMMS_MCP_TOKEN, minted at launch)" in out.out
    assert "tools are off" not in out.err


def test_a_codex_launch_without_tools_says_so(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert codex_wrapper.main(["--name", "coder", "--dry-run"]) == 0
    out = capsys.readouterr()
    assert "  tools " not in out.out
    assert ("moxi-comms-codex: comms' tools are off for this session: comms' daemon "
            "isn't running; `moxi comms send` still works") in out.err


@pytest.fixture
def fake_host(tmp_path):
    """A stand-in for turns' Codex host: it records what it got and waits."""
    out = tmp_path / "host.out"
    script = tmp_path / "moxi-turns-codex-host"
    script.write_text(textwrap.dedent(f"""\
        #!/bin/sh
        echo "token $MOXI_COMMS_MCP_TOKEN" >> {out}
        echo "url $MOXI_COMMS_MCP_URL" >> {out}
        echo "reach $MOXI_COMMS_SHELL_REACH" >> {out}
        echo "args $*" >> {out}
        while [ "$1" != "--instructions-file" ]; do shift; done
        cp "$2" {tmp_path}/instructions.seen
        echo started >> {out}
        while [ ! -e {tmp_path}/release ]; do sleep 0.05; done
        """))
    script.chmod(0o755)
    return SimpleNamespace(script=script, out=out, release=tmp_path / "release",
                           instructions=tmp_path / "instructions.seen")


@LAUNCHES
def test_a_codex_launch_stamps_the_pair_for_the_host_and_names_the_tools(
        serving, fake_host):
    code = ("import moxi.paths, moxi_turns\n"
            f"moxi.paths.script = lambda name: __import__('pathlib').Path("
            f"{str(fake_host.script)!r})\n"
            "moxi_turns.codex_host_available = lambda: True\n"
            "moxi_turns.codex_host_refusal = lambda env=None: None\n"
            "from moxi_comms.adapters import codex_wrapper\n"
            "raise SystemExit(codex_wrapper.main(['--name', 'coder', '--no-window']))\n")
    proc = subprocess.Popen([sys.executable, "-c", code], env=dict(os.environ),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert wait_until(lambda: fake_host.out.exists()
                          and "started" in fake_host.out.read_text(), timeout=20), \
            proc.stderr.read() if proc.poll() is not None else "the host did not start"
        lines = dict(ln.split(" ", 1) for ln in fake_host.out.read_text().splitlines()
                     if " " in ln)
        token = lines["token"]
        assert len(token) >= 43 and lines["url"] == serving.mcp_url
        assert token not in lines["args"], "never in the host's argv"
        # The launch carries the tools, so its network is off and its shell can't reach
        # comms: the instructions say the tools are the way to send.
        assert "sandbox_workspace_write.network_access=false" in lines["args"]
        assert lines["reach"] == "off"
        instructions = fake_host.instructions.read_text()
        assert instructions.startswith(context.TOOLS_BLOCK)
        assert instructions.endswith(f"\n\n{context.NO_SHELL_LINE}")
        # The adapter registered the token's hash for its binding before it said bound.
        row = serving.mcp_tokens.verify(token)
        assert row is not None and row.identity == "coder" and row.bound
    finally:
        fake_host.release.touch()
        out, err = proc.communicate(timeout=20)
    assert proc.returncode == 0, err
    assert token not in out and token not in err
    assert f"  tools      {serving.mcp_url}" in out
    assert wait_until(lambda: "coder" not in serving.bindings, PROC_WAIT_S)


# ------------------------------------------------------------------- import cost

#: Modules the contributor and the listener must not load: each is read where it is
#: used, so turns' launch and session start don't pay for it.
HEAVY_AT_IMPORT = ("collections", "datetime", "enum", "re", "threading", "tomllib",
                   "typing", "urllib", "urllib.parse")


def test_the_contributor_and_listener_load_none_of_the_heavy_modules():
    """The modules a launch's import of the contributor and the listener adds hold none
    of `HEAVY_AT_IMPORT`, so a new top-level import shows here without a clock."""
    code = ("import sys\n"
            "before = set(sys.modules)\n"
            "import moxi_comms.mcp.additions, moxi_comms.listener\n"
            f"print(sorted((set(sys.modules) - before) & {set(HEAVY_AT_IMPORT)!r}))")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                          text=True, timeout=120, env=dict(os.environ))
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "[]"


@pytest.mark.timed
def test_the_contributor_and_listener_import_light(timed_reading):
    """turns imports both at every launch and session start: under 10 ms together, and
    none of the endpoint's libraries.

    The cost is the best of up to five imports. Load from outside the check (another
    suite on the machine) only ever adds to a run's time, so one quiet run shows what
    the import costs; a quiet machine passes on the first. The test runs only in
    `moxi-dev timed`, which measures when other work on the machine is light, so the
    bound is the budget itself, times the run's `timed_slack()`."""
    bound = 10_000 * timed_slack()
    mods = ("moxi_comms", "moxi_comms.mcp", "moxi_comms.mcp.additions",
            "moxi_comms.listener")
    code = ("import sys, moxi_comms.mcp.additions as a, moxi_comms.listener\n"
            "a.additions(type('R', (), {'env': {}})())\n"
            "print(sorted({n.split('.')[0] for n in sys.modules} & "
            "{'mcp', 'uvicorn', 'starlette'}))")
    totals = []
    for _ in range(5):
        done = subprocess.run([sys.executable, "-I", "-X", "importtime", "-c", code],
                              capture_output=True, text=True, timeout=120,
                              env=dict(os.environ))
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == "[]"
        total = 0
        for line in done.stderr.splitlines():
            parts = line.split("|")
            # A cumulative time holds the imports nested under it (their names indented
            # further), so only the imports at the top of the tree are added up; adding
            # a nested one too would count its time twice.
            if (len(parts) == 3 and parts[2].strip() in mods
                    and not parts[2].startswith("  ")):
                total += int(parts[1])
        assert total > 0, done.stderr
        totals.append(total)
        if total < bound:
            break
    timed_reading(min(totals), 10_000, "us", clock="child")
    assert min(totals) < bound, totals
