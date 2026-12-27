"""comms' answer to turns' start count (`start_preview.preview`): its text is what a start
gives, by harness and target, against the listener's start answer and each wrapper's
written instructions; its tools are what the daemon's endpoint lists
(`test_mcp_tools.py`); it changes nothing; and turns counts it beside the other packages'
previews."""

from __future__ import annotations

import functools
import json
import os
import shutil
import socket
import stat
import time
from pathlib import Path
from types import SimpleNamespace

import moxi_turns
import pytest
from conftest import write_config
from moxi_dev.testing import timed_slack

from moxi_comms import listener, start_preview
from moxi_comms.adapters import acp, acp_wrapper, codex_wrapper, hosted_wrapper, session
from moxi_comms.adapters import opencode_wrapper, pi_wrapper, shell_send
from moxi_comms.context import POSIX
from moxi_comms.daemon import Daemon
from moxi_comms.mcp.additions import CLAUDE_RULES, SERVER
from moxi_comms.mcp.definitions import NAMES_OF_TOOLS, definitions
from moxi_comms.paths import daemon_socket

SID = "5e55a1d0-0000-4000-8000-0000000000f7"
NAME = "worker"
#: Another session's stamps, as a launch from inside it inherits them.
OTHER_STAMPS = {"MOXI_COMMS_NAME": "elsewhere", "MOXI_COMMS_SCOPE": "proj-z",
                "MOXI_COMMS_DIRECTORS": "boss@proj-z",
                "MOXI_COMMS_POLICY_DIRECTORS": "boss@proj-z",
                "MOXI_COMMS_COMMAND": "/elsewhere/moxi comms",
                "MOXI_COMMS_PATH_CLASS": "different",
                "MOXI_COMMS_MCP_TOKEN": "not-this-sessions",
                "MOXI_COMMS_MCP_URL": "http://127.0.0.1:9/mcp",
                "MOXI_COMMS_SHELL_REACH": "off"}


# --------------------------------------------------------------------------- the rig

@pytest.fixture
def serving(rig):
    """The rig's daemon started again serving comms' own tools on a free port."""
    rig.daemon.stop()
    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False,
                    serve_tools=True, mcp_port=0)
    rig.daemon = daemon
    daemon.start()
    return daemon


@pytest.fixture
def offline(rig):
    """No daemon at all: the rig's is stopped."""
    rig.daemon.stop()


@pytest.fixture(autouse=True)
def judged_as_linux(monkeypatch, pi_shell_available):
    """Compare preview and wrapper under Linux policy with Pi's default shell present."""
    monkeypatch.setattr(shell_send, "answer",
                        functools.partial(shell_send.answer, platform="linux"))


def daemon_for(request_, *, tools: bool):
    """The daemon a test runs against: one serving the tools, or the rig's own."""
    return request_.getfixturevalue("serving" if tools else "rig")


@pytest.fixture
def lookups(monkeypatch):
    """turns' shell lookups for Codex and OpenCode answer what a PATH lookup of `moxi`
    answers, as a POSIX shell's, for the wrappers; with `armed` set they fail if called."""
    state = {"armed": False}

    def found(env):
        if state["armed"]:
            raise AssertionError("the preview asked an agent shell")
        path = shutil.which("moxi", path=env.get("PATH"))
        return SimpleNamespace(shell=SimpleNamespace(kind=POSIX), path=path)

    monkeypatch.setattr(moxi_turns, "codex_command_lookup", found)
    monkeypatch.setattr(moxi_turns, "opencode_command_lookup",
                        lambda _binary, _version, env: found(env))
    monkeypatch.setattr(opencode_wrapper, "_binary", lambda env: "/bin/opencode")
    monkeypatch.setattr(moxi_turns.opencode, "version_text", lambda binary: "1.0.0")
    return state


def request(harness: str, *, name: str | None = NAME, env=None, cwd=None, **settings):
    return moxi_turns.PreviewRequest(harness, cwd or os.getcwd(), name, settings,
                                    dict(os.environ if env is None else env))


def preview(harness: str, **kw):
    return start_preview.preview(request(harness, **kw))


def by_kind(parts) -> dict:
    assert len({p.kind for p in parts}) == len(parts)
    return {p.kind: p for p in parts}


def text_of(harness: str, **kw) -> str:
    return by_kind(preview(harness, **kw))["text"].text


# --------------------------------------------------------------------------- the starts

def claude_start(*, scope=None, directors=(), use_policy=True, tools=False,
                 given=None) -> str | None:
    """What comms' listener answers at the start of a Claude Code session as its wrapper
    builds it (`session.main`), with the tools pair its dry run stamps where they are
    `given` (served, `tools`, by default)."""
    from moxi_comms import config
    from moxi_comms import directors as directors_mod
    from moxi_comms.scoping import GLOBAL, qualify

    own = qualify(NAME, scope or GLOBAL)
    full, policy = directors_mod.effective(list(directors), config.load(), own=own,
                                           use_policy=use_policy)
    choice = session._claude_comms()
    s = session.Session(SID, name=NAME, scope=scope, global_=not scope, directors=full,
                        policy_directors=policy,
                        comms=None if choice is None else choice.command,
                        path_class=None if choice is None else choice.path_class)
    s.write()
    env = s.env()
    url, _why = session.tools_endpoint()
    assert (url is not None) == tools
    session.stamp_tools(env, url if (tools if given is None else given) else None,
                        token=session.MINTED_AT_LAUNCH)
    return listener.answer(moxi_turns.SessionEvent(event="start", harness="claude",
                                                   session_id=SID, env=env))


def wrapper_text(which: str, monkeypatch, cwd, *words, harness=None) -> str:
    """The layer one `which`'s wrapper writes for a launch of `words`, the daemon asked
    for the tools and the roster as at a launch."""
    argv = ["--name", NAME, *words]
    if which == "codex":
        module = codex_wrapper
        launch = codex_wrapper.plan(codex_wrapper.build_parser().parse_args(argv),
                                    cwd=str(cwd), endpoint=session.tools_endpoint)
    elif which == "opencode":
        module = opencode_wrapper
        launch = opencode_wrapper.plan(opencode_wrapper.build_parser().parse_args(argv),
                                       cwd=str(cwd), endpoint=session.tools_endpoint)
    elif which == "terminal":
        module = acp_wrapper
        launch = acp_wrapper.plan(
            acp_wrapper.terminal_args(["--harness", harness, *argv, "--", harness]),
            check_profile=lambda *_: None, host=acp_wrapper.TERMINAL,
            endpoint=session.tools_endpoint)
    else:
        module = acp_wrapper
        launch = acp_wrapper.plan(
            acp_wrapper.build_parser().parse_args(["--harness", harness, *argv]),
            check_profile=lambda *_: None, endpoint=session.tools_endpoint)

    def shared(_item, _binary, _argv, _env, **kw):
        kw["after_bind"]()
        return 0

    monkeypatch.setattr(hosted_wrapper, "launch", shared)
    assert module.start(launch, "/bin/host") == 0
    return launch.instructions.read_text(encoding="utf-8")


def bound(bind_answered, harness: str, *, scope=None):
    """The name bound as the harness's adapter binds it at a start."""
    from moxi_comms.client import steering
    from moxi_comms.scoping import GLOBAL

    return bind_answered(name=NAME, scope=scope or GLOBAL,
                         adapter=acp.kind_for(harness), steering=steering("director", None))[0]


# =========================================================================== the table

@pytest.mark.parametrize("harness, target, routes", [
    ("claude", "terminal", {"text": "start-list", "tools": "launch"}),
    ("claude", "acp", {"text": "start-list", "tools": "launch"}),
    ("claude", "headless", {"text": "start-list", "tools": "launch"}),
    ("claude", "slot", {"text": "start-list", "tools": "launch"}),
    ("codex", "terminal", {"text": "launch", "tools": "launch"}),
    ("codex", "headless", {"text": "launch", "tools": "launch"}),
    ("codex", "acp", {"text": "launch", "tools": "launch"}),
    ("opencode", "slot", {"text": "launch", "tools": "launch"}),
    ("opencode", "acp", {"text": "launch", "tools": "launch"}),
    ("pi", "terminal", {}),
    ("pi", "headless", {}),
    ("copilot", "acp", {"text": "launch", "tools": "launch"}),
    ("antigravity", "acp", {"text": "launch", "tools": "launch"}),
    ("grok", "acp", {"text": "launch", "tools": "launch"}),
    ("muse", "acp", {"text": "launch", "tools": "launch"}),
    ("grok", "terminal", {"text": "launch"}),
    ("grok", "slot", {"text": "launch"}),
    ("muse", "terminal", {"text": "launch"}),
    ("grok", "headless", None),
    ("copilot", "terminal", None),
    ("antigravity", "slot", None),
    ("gemini", "acp", None),
    ("aider", "terminal", None),
])
def test_each_harness_and_target_gets_the_parts_of_the_table(serving, harness, target,
                                                             routes):
    parts = preview(harness, target=target)
    if routes is None:
        assert parts is None
        return
    assert {p.kind: p.route for p in parts} == routes
    assert all(p.text for p in parts)


def test_the_target_defaults_to_the_terminal(serving):
    assert preview("grok") == preview("grok", target="terminal")
    assert [p.kind for p in preview("grok")] == ["text"]


@pytest.mark.parametrize("name", [None, ""])
@pytest.mark.parametrize("harness", ["claude", "codex", "pi", "grok"])
def test_a_session_with_no_name_gets_nothing(serving, harness, name):
    assert preview(harness, name=name) is None


def test_a_name_or_scope_comms_does_not_take_raises(offline):
    with pytest.raises(ValueError):
        preview("claude", name="no such name")
    with pytest.raises(ValueError):
        preview("claude", scope="no/scope")


def test_a_config_that_cannot_be_read_raises(offline):
    from moxi_comms import config

    write_config(None, "[delivery\n")
    with pytest.raises(config.ConfigError):
        preview("codex")


def test_the_notes_say_what_the_agent_misses(serving):
    claude = by_kind(preview("claude"))
    codex = by_kind(preview("codex"))
    assert (claude["text"].note, claude["text"].if_off) == (
        "how it uses its mail",
        "it won't be told how to use its mail, or who joins and leaves")
    assert (codex["text"].note, codex["text"].if_off) == (
        "how it uses its mail", "it won't be told how to use its mail")
    assert (claude["tools"].note, claude["tools"].if_off) == ("its six message tools", "")
    assert all(p.most_chars is None and not p.kept
               for p in (*claude.values(), *codex.values()))


# =========================================================================== Claude Code

@pytest.mark.parametrize("tools", [True, False])
def test_claude_codes_text_is_the_listeners_start_answer(request, bind_answered, tools):
    daemon_for(request, tools=tools)
    bound(bind_answered, "claude")
    assert text_of("claude") == claude_start(tools=tools)


def test_the_tools_change_claude_codes_text(request, bind_answered):
    daemon_for(request, tools=True)
    bound(bind_answered, "claude")
    with_tools = text_of("claude")
    assert with_tools == claude_start(tools=True)
    assert with_tools.startswith("You can message other agents with the comms tools.")


def test_claude_codes_text_with_a_declared_director(rig, bind_answered):
    bound(bind_answered, "claude")
    got = text_of("claude", director=["boss"])
    assert got == claude_start(directors=["boss"])
    assert got != claude_start()
    assert text_of("claude", director="boss") == got


def test_claude_codes_text_with_the_machines_director(rig, bind_answered):
    write_config(None, '[policy]\ndirectors = ["chief"]\n')
    bound(bind_answered, "claude")
    assert text_of("claude") == claude_start()
    assert (text_of("claude", takes_policy_directors=False)
            == claude_start(use_policy=False))


def test_claude_codes_text_in_a_scope(rig, bind_answered):
    bound(bind_answered, "claude", scope="proj-a")
    assert text_of("claude", scope="proj-a") == claude_start(scope="proj-a")


def test_claude_codes_text_with_the_daemon_off(offline):
    got = text_of("claude")
    assert got == claude_start()
    assert "offline" in got.lower() or "not running" in got.lower()


@pytest.mark.parametrize("harness, target", [("claude", "terminal"), ("codex", "terminal"),
                                             ("copilot", "acp"), ("grok", "terminal")])
def test_the_own_row_is_the_one_a_fresh_bind_gives(rig, bind_answered, harness, target):
    before = text_of(harness, target=target)
    assert NAME in before
    bound(bind_answered, harness)
    assert text_of(harness, target=target) == before


def test_a_standing_name_gets_its_standing_tier(rig):
    info = {"bindings": [], "standing": [{"kind": "agent", "qualified": NAME}]}
    (row,) = start_preview.with_own_row(info, qualified=NAME, name=NAME, scope="global",
                                        adapter="claude-shim")["bindings"]
    assert row["tier"] == "standing"
    (row,) = start_preview.with_own_row({"bindings": []}, qualified=NAME, name=NAME,
                                        scope="global", adapter="claude-shim")["bindings"]
    assert row["tier"] == "chosen"


def test_another_sessions_stamps_change_nothing(rig, bind_answered):
    bound(bind_answered, "claude")
    for harness in ("claude", "codex", "copilot"):
        target = "acp" if harness == "copilot" else "terminal"
        plain = preview(harness, target=target)
        stamped = preview(harness, target=target, env={**os.environ, **OTHER_STAMPS})
        assert [(p.kind, p.text, p.later_text) for p in stamped] == [
            (p.kind, p.text, p.later_text) for p in plain]


# =========================================================================== the wrappers

@pytest.mark.parametrize("sandbox", [None, "read-only", "workspace-write",
                                     "danger-full-access"])
@pytest.mark.parametrize("tools", [True, False])
def test_codexs_text_is_what_its_wrapper_writes(request, bind_answered, lookups,
                                                monkeypatch, tmp_path, sandbox, tools):
    daemon_for(request, tools=tools)
    words = [] if sandbox is None else ["--sandbox", sandbox]
    bound(bind_answered, "codex")
    written = wrapper_text("codex", monkeypatch, tmp_path, *words)
    lookups["armed"] = True
    settings = {} if sandbox is None else {"sandbox": sandbox}
    assert text_of("codex", **settings) == written


@pytest.mark.parametrize("override", [None, "true", "false"])
def test_codex_network_reach_matches_the_wrapper(serving, bind_answered, lookups,
                                                monkeypatch, tmp_path, override):
    config = ([] if override is None else
              [f"sandbox_workspace_write.network_access={override}"])
    words = ["--sandbox", "workspace-write"]
    for item in config:
        words.extend(["--option", item])
    bound(bind_answered, "codex")
    written = wrapper_text("codex", monkeypatch, tmp_path, *words)
    lookups["armed"] = True
    future_dir = tmp_path / "future"
    assert text_of("codex", cwd=str(future_dir), sandbox="workspace-write",
                   config=config) == written
    assert not future_dir.exists()


@pytest.mark.parametrize("item", ["bad-option", "sandbox_mode='workspace-write'"])
def test_the_codex_preview_refuses_config_the_host_refuses(offline, item):
    with pytest.raises(codex_wrapper.Refused):
        preview("codex", config=[item])


@pytest.mark.parametrize("tools", [True, False])
def test_opencodes_text_is_what_its_wrapper_writes(request, bind_answered, lookups,
                                                   monkeypatch, tmp_path, tools):
    daemon_for(request, tools=tools)
    bound(bind_answered, "opencode")
    written = wrapper_text("opencode", monkeypatch, tmp_path)
    lookups["armed"] = True
    assert text_of("opencode", target="slot") == written


@pytest.mark.parametrize("harness, mode", [("copilot", None), ("antigravity", "auto"),
                                           ("antigravity", None)])
@pytest.mark.parametrize("tools", [True, False])
def test_an_acp_launchs_text_is_what_its_wrapper_writes(request, bind_answered, lookups,
                                                        monkeypatch, tmp_path, harness,
                                                        mode, tools):
    daemon_for(request, tools=tools)
    bound(bind_answered, harness)
    words = [] if mode is None else ["--mode", mode]
    written = wrapper_text("acp", monkeypatch, tmp_path, *words, harness=harness)
    lookups["armed"] = True
    settings = {"target": "acp"} if mode is None else {"target": "acp", "mode": mode}
    assert text_of(harness, **settings) == written


def test_a_terminal_launchs_text_is_what_its_wrapper_writes(request, bind_answered,
                                                            lookups, monkeypatch,
                                                            tmp_path):
    """The terminal adapter binds asking for each message (`asks`), which needs a claim; the
    roster's text names no row's `asks`, so the name is bound here without it."""
    daemon_for(request, tools=True)
    bound(bind_answered, "grok")
    written = wrapper_text("terminal", monkeypatch, tmp_path, harness="grok")
    lookups["armed"] = True
    assert text_of("grok", target="terminal") == written
    assert "mcp__comms" not in written


@pytest.mark.parametrize("which, harness", [("codex", "codex"), ("opencode", "opencode"),
                                            ("acp", "copilot")])
def test_a_wrappers_text_with_the_daemon_off(offline, lookups, monkeypatch, tmp_path,
                                             which, harness):
    written = wrapper_text(which, monkeypatch, tmp_path,
                           harness=None if which != "acp" else harness)
    lookups["armed"] = True
    target = {"acp": "acp", "opencode": "slot"}.get(which, "terminal")
    assert text_of(harness, target=target) == written


# =========================================================================== the tools

@pytest.mark.parametrize("harness, names", [
    ("codex", "- mcp__comms"),
    ("claude", "\n".join(CLAUDE_RULES)),
    ("opencode", "\n".join(CLAUDE_RULES)),
    ("pi", "\n".join(CLAUDE_RULES)),
    ("copilot", "\n".join(CLAUDE_RULES)),
])
def test_the_tools_part_names_them_as_the_agents_tool_lists_them(serving, harness, names):
    target = "acp" if harness == "copilot" else "terminal"
    (tools,) = [p for p in preview(harness, target=target, comms_tools=True)
                if p.kind == "tools"]
    assert (tools.route, tools.text) == ("launch", names)
    assert [json.loads(line) for line in tools.later_text.splitlines()] == definitions(
        "never")
    assert tools.note == start_preview.TOOLS_NOTE


def test_the_six_names_are_comms_tools_names():
    assert CLAUDE_RULES == tuple(f"mcp__{SERVER}__{n}" for n in NAMES_OF_TOOLS)


@pytest.mark.parametrize("harness", ["claude", "codex", "pi", "copilot"])
def test_a_daemon_that_does_not_serve_the_tools_gives_no_tools_part(rig, harness):
    target = "acp" if harness == "copilot" else "terminal"
    assert session.tools_endpoint()[0] is None
    assert [p for p in preview(harness, target=target) if p.kind == "tools"] == []


@pytest.mark.parametrize("enabled", [True, False])
def test_with_the_daemon_off_the_mcp_setting_decides(offline, enabled):
    if not enabled:
        write_config(None, "[mcp]\nenabled = false\n")
    tools = [p for p in preview("codex") if p.kind == "tools"]
    if not enabled:
        assert tools == []
        return
    (part,) = tools
    assert part.note == start_preview.TOOLS_NOTE_OFF
    assert part.note == "its six message tools, once comms runs"
    assert part.text == "- mcp__comms"


def test_the_definitions_carry_the_configs_expiry(offline):
    write_config(None, "[delivery]\nexpiry = \"2h\"\n")
    (part,) = [p for p in preview("claude", env={
        k: v for k, v in os.environ.items() if k != "MOXI_COMMS_DELIVERY_EXPIRY"})
               if p.kind == "tools"]
    assert part.later_text.splitlines() == [
        json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in definitions("2h")]


# =========================================================================== the daemon

@pytest.fixture
def silent(offline):
    """A socket at the daemon's address that takes connections and never answers."""
    path = daemon_socket()
    listening = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    listening.bind(str(path))
    listening.listen(8)
    yield path
    listening.close()
    path.unlink()


def _silent_preview() -> float:
    """A preview against the silent daemon: it raises; how long it took."""
    began = time.monotonic()
    with pytest.raises(TimeoutError):
        preview("codex")
    took = time.monotonic() - began
    assert took >= start_preview.DAEMON_WAIT_S - 0.05, took
    return took


@pytest.mark.skipif(os.name == "nt", reason="the silent daemon is a POSIX socket")
def test_a_daemon_that_never_answers_raises(silent):
    took = _silent_preview()
    assert took < 3 * start_preview.DAEMON_WAIT_S, took


@pytest.mark.skipif(os.name == "nt", reason="the silent daemon is a POSIX socket")
@pytest.mark.timed
def test_a_daemon_that_never_answers_raises_within_its_time(silent, timed_reading):
    """As above, the connecting and both reads within `DAEMON_WAIT_S` and a little."""
    took = _silent_preview()
    budget = start_preview.DAEMON_WAIT_S + 0.3
    timed_reading(took, budget, "s")
    assert took < budget * timed_slack(), took


@pytest.mark.skipif(os.name == "nt", reason="the silent daemon is a POSIX socket")
def test_turns_shows_a_silent_daemons_comms_unknown_and_the_others_rows(silent,
                                                                         tmp_path):
    parts = moxi_turns.start_parts(request("codex", cwd=str(tmp_path)))
    assert parts.answers["comms"].reason == "its preview raised TimeoutError"
    assert parts.answers["directories"].reason is None
    rows = moxi_turns.start_cost(parts).rows
    (comms,) = [r for r in rows if r.name == "comms"]
    assert not comms.is_known and comms.chars is None


def test_a_preview_reads_the_daemon_on_one_connection(rig, monkeypatch):
    from moxi_comms import client as client_mod

    made = []
    real = client_mod.DaemonClient.connect

    def connect(self):
        made.append(self)
        return real(self)

    monkeypatch.setattr(client_mod.DaemonClient, "connect", connect)
    preview("claude")
    assert len(made) == 1


def test_a_busy_daemon_is_unknown_after_one_connection(rig, monkeypatch):
    from moxi import ipc

    made = []
    real = ipc.connect

    def connect(address, **kw):
        made.append(address)
        return real(address, **kw)

    monkeypatch.setattr(ipc, "connect", connect)
    monkeypatch.setattr(rig.daemon.host, "max_connections", rig.daemon.host.connections)
    parts = moxi_turns.start_parts(request("claude"))
    assert made == [str(daemon_socket())]
    assert parts.answers["comms"].reason == "its preview raised DaemonError"


def test_a_busy_hello_is_unknown(rig, monkeypatch):
    from moxi import ipc

    from moxi_comms import wire
    from moxi_comms.client import DaemonError

    def hello(*args, **kw):
        raise ipc.RpcError(wire.BUSY, "no room for this connection")

    monkeypatch.setattr(ipc.Client, "hello", hello)
    with pytest.raises(DaemonError, match="no room for this connection"):
        preview("claude")


@pytest.mark.skipif(os.name == "nt", reason="Windows uses named pipes")
def test_a_long_runtime_preview_preserves_the_short_socket_dir(offline, rig, monkeypatch):
    from moxi import paths

    runtime = paths.Layout("comms").runtime_dir()
    short_root = Path(paths._SHORT_ROOT) / "short"
    monkeypatch.setattr(paths, "_SHORT_ROOT", str(short_root))
    monkeypatch.setenv("MOXI_COMMS_RUNTIME_DIR", str(runtime / ("r" * 100)))
    assert "once comms runs" in by_kind(preview("claude"))["tools"].note
    assert not short_root.exists()

    daemon = Daemon(rig.record, clock=rig.clock, start_trim_thread=False,
                    serve_tools=True, mcp_port=0)
    rig.daemon = daemon
    daemon.start()
    short_dir = daemon_socket().parent
    assert short_dir.parent == short_root
    short_dir.chmod(0o755)
    assert by_kind(preview("claude"))["tools"].note == "its six message tools"
    assert stat.S_IMODE(short_dir.stat().st_mode) == 0o755


# ====================================================================== nothing changes

def tree(*roots) -> dict:
    """Every path under `roots`, with its kind, size, time and bytes."""
    seen = {}
    for root in roots:
        root = Path(root)
        if not root.exists():
            seen[str(root)] = None
            continue
        for path in sorted([root, *root.rglob("*")]):
            st = path.lstat()
            body = path.read_bytes() if path.is_file() and not path.is_symlink() else None
            seen[str(path)] = (st.st_mode, st.st_size, st.st_mtime_ns, body)
    return seen


def roots() -> list:
    from moxi.paths import Layout

    out = [os.environ["MOXI_COMMS_HOME"], os.environ["MOXI_COMMS_RUNTIME_DIR"],
           os.environ["CLAUDE_CONFIG_DIR"], os.environ["MOXI_TURNS_CONFIG_HOME"]]
    for module in ("comms", "turns", "directories"):
        layout = Layout(module)
        out += [layout.state_dir(), layout.config_dir(), layout.cache_dir(),
                layout.data_dir()]
    return sorted({str(r) for r in out})


@pytest.mark.parametrize("on", [True, False])
def test_a_preview_changes_nothing(request, bind_answered, monkeypatch, capsys, caplog,
                                   tmp_path, on):
    import logging
    import subprocess

    from moxi_comms.mcp import tokens

    if on:
        daemon_for(request, tools=True)
        client = bound(bind_answered, "claude")
    else:
        request.getfixturevalue("offline")

    def refused(*_a, **_k):
        raise AssertionError("a preview started something")

    for target, name in ((subprocess, "Popen"), (os, "fork"), (os, "posix_spawn"),
                         (os, "posix_spawnp"), (os, "system"), (tokens, "mint")):
        if hasattr(target, name):
            monkeypatch.setattr(target, name, refused)
    agents = client.call("agents") if on else None
    before = tree(*roots())
    caplog.set_level(logging.DEBUG)
    asked = [request_ for request_ in (
        request_of("claude"), request_of("codex", sandbox="read-only"),
        request_of("opencode", target="slot"), request_of("pi"),
        request_of("copilot", target="acp"), request_of("grok"))]
    for one in asked:
        start_preview.preview(one)
    parts = moxi_turns.start_parts(request_of("claude", cwd=str(tmp_path)))
    assert parts.answers["comms"].reason is None, parts.answers["comms"].reason
    assert parts.answers["directories"].reason is None
    assert tree(*roots()) == before
    if on:
        assert client.call("agents") == agents
    said = capsys.readouterr()
    assert (said.out, said.err) == ("", "")
    ours = {"MainThread", "comms-start-preview", "turns-preview-comms",
            "turns-preview-directories"}
    assert [r.getMessage() for r in caplog.records if r.threadName in ours] == []


def request_of(harness: str, *, cwd=None, **settings):
    return moxi_turns.PreviewRequest(harness, cwd or os.getcwd(), NAME, settings,
                                    dict(os.environ))


# =========================================================================== through turns

def comms_rows(cost) -> dict:
    return {(r.kind, r.route): r for r in cost.rows if r.name == "comms"}


def set_order(order) -> None:
    from moxi.paths import Layout

    path = Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"[start]\norder = {json.dumps(order)}\n", encoding="utf-8")


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_turns_asks_both_installed_previews(serving, tmp_path, harness):
    parts = moxi_turns.start_parts(request_of(harness, cwd=str(tmp_path)))
    assert parts.answers["comms"].reason is None
    assert parts.answers["directories"].reason is None
    assert [(p.kind, p.route, p.text, p.later_text) for p in parts.answers["comms"].parts] \
        == [(p.kind, p.route, p.text, p.later_text)
            for p in start_preview.preview(request_of(harness, cwd=str(tmp_path)))]


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_comms_in_off_loses_its_text_on_both_routes_and_keeps_its_tools(serving, tmp_path,
                                                                        harness):
    set_order(["comms", "directories"])
    parts = moxi_turns.start_parts(request_of(harness, cwd=str(tmp_path)))
    on, off = moxi_turns.start_cost(parts), moxi_turns.start_cost(parts, off=("comms",))
    route = "start-list" if harness == "claude" else "launch"
    assert comms_rows(on)[("text", route)].chars > 0
    text = comms_rows(off)[("text", route)]
    assert text.is_off and not text.chars
    assert text.if_off == (start_preview.CLAUDE_TEXT_IF_OFF if harness == "claude"
                           else start_preview.TEXT_IF_OFF)
    assert comms_rows(off)[("tools", "launch")] == comms_rows(on)[("tools", "launch")] \
        or comms_rows(off)[("tools", "launch")].chars == comms_rows(on)[
            ("tools", "launch")].chars
    assert off.total_chars < on.total_chars


def test_comms_off_the_start_list_still_counts_on_codex_and_is_unlisted_on_claude(
        serving, tmp_path):
    set_order(["directories"])
    codex = moxi_turns.start_cost(moxi_turns.start_parts(
        request_of("codex", cwd=str(tmp_path))))
    text = comms_rows(codex)[("text", "launch")]
    assert text.chars == len(by_kind(preview("codex"))["text"].text)
    claude = moxi_turns.start_cost(moxi_turns.start_parts(
        request_of("claude", cwd=str(tmp_path))))
    assert "comms" in claude.unlisted
    assert ("text", "start-list") not in comms_rows(claude)
    assert ("tools", "launch") in comms_rows(claude)


# ================================================================ served and given

def kinds(harness: str, **kw) -> set:
    return {p.kind for p in preview(harness, **kw)}


@pytest.fixture
def accepts(tmp_path, monkeypatch) -> dict:
    """The rows of a Claude Code launch in `acceptEdits` that may write a words file."""
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    monkeypatch.setenv("MOXI_LAUNCHER_SCRATCH", str(scratch_dir))
    return {"permission_mode": "acceptEdits", "add_dir": [str(scratch_dir)]}


def claude_gives(mode: str | None, *flags) -> bool:
    """Whether the Claude wrapper gives a served launch in `mode` the tools, by its own
    test (`session.main`)."""
    choice = session._claude_comms()
    flags = [*flags, *([] if mode is None else ["--permission-mode", mode])]
    found = shell_send.answer("claude", cwd=os.getcwd(), env=dict(os.environ),
                              command=None if choice is None else choice.command,
                              flags=flags)
    return session.tools_given("served", asked=False, answer=found)


@pytest.mark.parametrize("mode, given", [(None, True), ("default", True), ("plan", True),
                                         ("acceptEdits", False),
                                         ("bypassPermissions", False)])
def test_claude_codes_start_where_its_shell_sends_or_not_is_the_real_one(
        serving, bind_answered, accepts, mode, given):
    bound(bind_answered, "claude")
    settings = {"add_dir": accepts["add_dir"], "permission_mode": mode}
    assert claude_gives(mode, "--add-dir", *accepts["add_dir"]) is given
    assert text_of("claude", **settings) == claude_start(tools=True, given=given)
    assert ("tools" in kinds("claude", **settings)) is given


def test_claude_codes_launch_settings_rows_count(serving, accepts):
    asks = {"permissions": {"ask": ["Bash"]}}
    assert "tools" not in kinds("claude", **accepts)
    assert "tools" in kinds("claude", permission_mode="acceptEdits")
    assert "tools" in kinds("claude", **accepts, settings=json.dumps(asks))
    assert "tools" in kinds("claude", **accepts, disallowed_tools=["Bash"])
    assert "tools" in kinds("claude", **accepts, tools=["Read"])
    assert "tools" in kinds("claude", **accepts, agent="reviewer")
    assert "tools" in kinds("claude", extra_flags=["--permission-mode", "default"])
    assert "tools" not in kinds("claude", add_dir=accepts["add_dir"],
                                extra_flags=["--permission-mode", "acceptEdits"])


def test_an_empty_list_is_a_row_nobody_set(serving, accepts):
    empty = {"tools": [], "disallowed_tools": [], "extra_flags": []}
    assert "tools" not in kinds("claude", **accepts, **empty)
    assert "tools" not in kinds("pi", tools=[], exclude_tools=[], extra_flags=[])


def test_pis_rows_that_pick_its_tools_count(serving):
    assert "tools" not in kinds("pi")
    assert "tools" in kinds("pi", tools=["read"])
    assert "tools" in kinds("pi", exclude_tools=["bash"])
    assert "tools" in kinds("pi", extra_flags=["--no-builtin-tools"])


@pytest.mark.parametrize("harness, settings", [
    ("claude", {"permission_mode": "bypassPermissions"}),
    ("codex", {"sandbox": "danger-full-access"}),
    ("opencode", {"target": "slot", "permission": ["external_directory=allow"]}),
    ("pi", {}),
])
def test_comms_tools_true_gives_them_where_the_shell_sends(serving, harness, settings):
    assert "tools" not in kinds(harness, **settings)
    assert "tools" in kinds(harness, comms_tools=True, **settings)


def test_claude_codes_start_with_comms_tools_is_the_one_with_tools(serving, bind_answered):
    bound(bind_answered, "claude")
    assert text_of("claude", permission_mode="acceptEdits", comms_tools=True) == \
        claude_start(tools=True)


@pytest.mark.parametrize("sandbox", ["danger-full-access", "workspace-write"])
def test_codexs_start_with_comms_tools_is_what_its_wrapper_writes(
        serving, bind_answered, lookups, monkeypatch, tmp_path, sandbox):
    bound(bind_answered, "codex")
    written = wrapper_text("codex", monkeypatch, tmp_path, "--sandbox", sandbox,
                           "--comms-tools")
    lookups["armed"] = True
    assert text_of("codex", sandbox=sandbox, comms_tools=True) == written
    assert "tools" in kinds("codex", sandbox=sandbox, comms_tools=True)


def test_an_opencode_project_rule_is_what_its_wrapper_reads(serving, bind_answered,
                                                            lookups, monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "opencode.json").write_text(json.dumps({"permission": {"bash": "ask"}}),
                                            encoding="utf-8")
    bound(bind_answered, "opencode")
    written = wrapper_text("opencode", monkeypatch, tmp_path)
    lookups["armed"] = True
    assert text_of("opencode", target="slot", cwd=str(tmp_path)) == written
    assert "tools" in kinds("opencode", target="slot", cwd=str(tmp_path))


@pytest.mark.parametrize(("settings", "given"), [
    ({"config": ["formatter=false"]}, True),
    ({"config": ["formatter=false"], "permission": ["external_directory=allow"]}, False),
    ({"permission": ['bash."*"=deny', "bash.git=allow"]}, True),
], ids=["ordinary-config-row", "outside-allowed", "nested-permission-patterns"])
def test_opencode_preview_reads_the_options_the_wrapper_reads(
        lookups, tmp_path, settings, given):
    composer = pytest.importorskip("moxi_launcher.compose.opencode")
    options_file = tmp_path / "options.json"
    options_file.write_text(json.dumps(composer.config_object(settings, "host"), sort_keys=True),
                            encoding="utf-8")
    args = opencode_wrapper.build_parser().parse_args(
        ["--name", NAME, "--options-file", str(options_file)])
    def endpoint():
        return "http://127.0.0.1:18450/mcp", ""

    launch = opencode_wrapper.plan(args, cwd=str(tmp_path), endpoint=endpoint)
    assert launch.gives_tools is given
    lookups["armed"] = True
    asked = request_of("opencode", cwd=str(tmp_path), target="slot", **settings)
    assert start_preview.gives_tools("opencode", asked, served=True) is given


@pytest.mark.parametrize("harness, settings", [
    ("claude", {"permission_mode": "acceptEdits", "comms_tools": True}),
    ("claude", {}),
    ("codex", {"comms_tools": True}),
    ("pi", {"comms_tools": True}),
])
def test_not_served_gives_no_tools_part_whatever_the_rows(rig, harness, settings):
    assert session.tools_endpoint()[0] is None
    assert "tools" not in kinds(harness, **settings)


@pytest.mark.parametrize("settings, given", [
    ({}, True), ({"permission_mode": "bypassPermissions"}, False),
    ({"permission_mode": "bypassPermissions", "comms_tools": True}, True)])
@pytest.mark.parametrize("enabled", [True, False])
def test_with_the_daemon_off_the_tools_part_needs_mcp_enabled_and_given(
        offline, settings, given, enabled):
    if not enabled:
        write_config(None, "[mcp]\nenabled = false\n")
    assert ("tools" in kinds("claude", **settings)) is (enabled and given)


def test_a_preview_starts_no_process(serving, bind_answered, lookups, monkeypatch):
    import subprocess

    lookups["armed"] = True

    def refused(*_a, **_k):
        raise AssertionError("the preview started a process")

    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(os, "fork", refused, raising=False)
    for harness, settings in (("claude", {"permission_mode": "acceptEdits"}),
                              ("claude", {}), ("codex", {"sandbox": "danger-full-access"}),
                              ("opencode", {"target": "slot"}), ("pi", {}),
                              ("copilot", {"target": "acp"})):
        assert preview(harness, **settings) is not None


@pytest.mark.parametrize("lead, directors", [(None, ()), ("boss", ()), ("boss", ("chief",))],
                         ids=["no-lead", "lead", "lead-beside-a-director"])
def test_the_own_row_with_steering_is_the_one_the_daemon_gives(rig, bind_answered, lead,
                                                                directors):
    from moxi_comms.client import DaemonClient, steering

    fields = ("steered_by", "lead", "takes_steer", "steering_told")
    previewed = start_preview.with_own_row(
        {"bindings": []}, qualified=NAME, name=NAME, scope="global", adapter="claude-shim",
        steered_by="director", lead=lead, directors=directors)
    (row,) = previewed["bindings"]
    bind_answered(name=NAME, global_=True, adapter="claude-shim",
                  steering=steering("director", lead, list(directors)))
    client = DaemonClient(daemon_socket()).connect()
    try:
        (bound_row,) = [b for b in client.call("agents")["bindings"]
                        if b.get("qualified") == NAME]
    finally:
        client.close()
    assert {k: row[k] for k in fields} == {k: bound_row[k] for k in fields}
    assert row["lead"] == (lead if not directors else None)


# ======================================== the launcher's own launches, previewed and run

URL = "http://127.0.0.1:18450/mcp"

#: A launch of the launcher's: its harness, its rows, and whether it gets the tools where
#: comms' daemon serves them.
LAUNCHES = [
    ("claude", {}, True),
    ("claude", {"permission_mode": "acceptEdits"}, False),
    ("claude", {"permission_mode": "acceptEdits", "tools": ["Read"]}, True),
    ("claude", {"permission_mode": "bypassPermissions"}, False),
    ("codex", {}, True),
    ("codex", {"config": ["sandbox_workspace_write.network_access=true"]}, False),
    ("codex", {"config": ["sandbox_workspace_write.network_access=true",
                          'shell_environment_policy.set.MOXI_LAUNCHER_SCRATCH="/elsewhere"']},
     False),
    ("codex", {"config": ["sandbox_workspace_write.network_access=true",
                          'sandbox_workspace_write.writable_roots=["/elsewhere"]']}, True),
    ("codex", {"sandbox": "read-only"}, True),
    ("codex", {"sandbox": "danger-full-access"}, False),
    ("opencode", {}, True),
    ("opencode", {"permission": ["external_directory=allow"]}, False),
    ("pi", {}, False),
    ("pi", {"exclude_tools": ["bash"]}, True),
]


@pytest.fixture
def launched(tmp_path, monkeypatch, lookups):
    """(the launcher's request to a preview, a way to run the same launch's wrapper) for a
    launch's rows, its scratch folder made only for the run."""
    api = pytest.importorskip("moxi_launcher.api")
    start_count = pytest.importorskip("moxi_launcher.start_count")
    from moxi_dev.testing import console_script

    fakes = tmp_path / "bin"
    fakes.mkdir()
    for name in ("claude", "codex", "opencode", "pi"):
        console_script(fakes, name)
    monkeypatch.setenv("PATH", f"{fakes}{os.pathsep}{os.environ.get('PATH', '')}")
    monkeypatch.setattr(api, "_identity_taken", lambda name, scope, replacing=None: None)
    work = tmp_path / "work"
    work.mkdir()

    def compose(harness, rows):
        asked = api.LaunchRequest(
            typed={"harness": harness, "identity": NAME, **rows}, cwd=str(work),
            request_id="r1", session_id=SID if harness == "claude" else None, actor="ann",
            off_posture=True)
        composition = api.preview(asked)
        previewed = start_count.preview_request(moxi_turns, asked, composition)
        return previewed, functools.partial(run, harness, composition, previewed.env)

    def run(harness, composition, env, *, is_served) -> dict:
        """The environment the wrapper gives the launch's agent."""
        os.makedirs(env["MOXI_LAUNCHER_SCRATCH"])
        for file in (composition.settings_file, composition.options_file,
                     composition.instructions_file):
            if file is not None:
                Path(file.path).parent.mkdir(parents=True, exist_ok=True)
                Path(file.path).write_text(file.text, encoding="utf-8")
        for key in set(os.environ) - set(env):
            monkeypatch.delenv(key)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        monkeypatch.chdir(work)
        words = list(composition.argv)
        words = words[words.index(harness) + 1:]
        endpoint = (lambda *_a, **_k: (URL, "")) if is_served else (
            lambda *_a, **_k: (None, "off"))
        if harness in ("codex", "opencode"):
            wrapper = {"codex": codex_wrapper, "opencode": opencode_wrapper}[harness]
            launch = wrapper.plan(wrapper.build_parser().parse_args(words), cwd=str(work),
                                  endpoint=endpoint)
            return {**launch.env(), **({"MOXI_COMMS_MCP_URL": URL} if launch.gives_tools
                                       else {})}
        wrapper = session if harness == "claude" else pi_wrapper
        monkeypatch.setattr(wrapper, "tools_endpoint", endpoint)
        seen = {}
        real = moxi_turns.launch_additions

        def additions(which, **kw):
            seen.update(kw["env"])
            return real(which, **kw)

        monkeypatch.setattr(moxi_turns, "launch_additions", additions)
        assert wrapper.main(["--dry-run", *words]) == 0
        return seen

    return compose


def require_launch_host(harness):
    if harness == "codex" and not moxi_turns.codex_host_available():
        pytest.skip("turns' Codex host is unavailable")


@pytest.mark.parametrize("harness, rows, given", LAUNCHES,
                         ids=[f"{h}-{json.dumps(r)[1:-1] or 'plain'}" for h, r, _ in LAUNCHES])
def test_a_launchers_preview_gives_the_launchs_answer(launched, harness, rows, given):
    require_launch_host(harness)
    previewed, run = launched(harness, rows)
    scratch = Path(previewed.env["MOXI_LAUNCHER_SCRATCH"])
    assert not scratch.exists()
    way = start_preview.gives(harness, str(previewed.settings["target"]))
    assert start_preview.gives_tools(way, previewed, served=True) is given
    assert start_preview.gives_tools(way, previewed, served=False) is False
    assert not scratch.exists(), "a preview makes nothing"
    env = run(is_served=True)
    assert ("MOXI_COMMS_MCP_URL" in env) is given
    assert "MOXI_COMMS_MESSAGE_FILE_DIR" not in env


@pytest.mark.parametrize("harness, rows, keeps", [
    ("claude", {}, True), ("claude", {"permission_mode": "acceptEdits"}, False),
    ("codex", {}, False), ("codex", {"sandbox": "read-only"}, True),
    ("opencode", {}, True), ("pi", {}, False)])
def test_a_launchers_launch_without_tools_keeps_the_working_dir_only_where_it_must(
        launched, harness, rows, keeps):
    require_launch_host(harness)
    _previewed, run = launched(harness, rows)
    env = run(is_served=False)
    assert "MOXI_COMMS_MCP_URL" not in env
    assert (env.get("MOXI_COMMS_MESSAGE_FILE_DIR") == "cwd") is keeps


@pytest.mark.parametrize("text, given", [
    ('sandbox_workspace_write = { writable_roots = ["/mine"] }\n', False),
    ("this is no TOML\n", True),
], ids=["kept-beside-the-scratch-folder", "unreadable-leaves-it-out"])
def test_the_persons_own_codex_dirs_count_as_at_the_launch(launched, text, given):
    require_launch_host("codex")
    config = Path(os.environ["HOME"]) / ".codex/config.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(text, encoding="utf-8")
    previewed, run = launched(
        "codex", {"config": ["sandbox_workspace_write.network_access=true"]})
    roots = start_preview._codex_roots(previewed)
    assert roots == ([] if given else ["/mine", previewed.env["MOXI_LAUNCHER_SCRATCH"]])
    assert start_preview.gives_tools("codex", previewed, served=True) is given
    assert ("MOXI_COMMS_MCP_URL" in run(is_served=True)) is given
