"""The worker ceiling on Grok Build and Muse Code: a subagent whose made record grows gets
the warning once, is refused past the hard mark and can then write its hand-off file and
nothing else, read by each harness's own tool names. A Grok subagent is a session of its
own, found by its own id whether the call comes over ACP (the parent's session id, the
child's as `agent_id`) or from the hook in Grok's own folder (the child's id in both
places); its size is a tool call's `totalTokens`, and a turn's sum is never one. A Muse
subagent is the child its parent's `child_session_bound` line names. Records are
sessions' own writers; calls go through turns' runner and turns' Grok ping, as the
endpoint and the hook run them."""

import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

from moxi import modules
from moxi_sessions import api as sessions
from moxi_usage import allowlist, ceiling

from conftest import write_config

GrokSession = sessions.testing.GrokSession
MuseSession = sessions.testing.MuseSession
grok_usage = sessions.testing.grok_usage
muse_usage = sessions.testing.muse_usage

PARENT = "0190d000-0000-7000-8000-00000000a1a1"
CHILD = "0190d000-0000-7000-8000-00000000a1c1"
M_PARENT = "0190e000-0000-7000-8000-00000000b2a1"
M_CHILD = "0190e000-0000-7000-8000-00000000b2c1"
M_AGENT = "0190e000-0000-7000-8000-00000000b2d1"
WARN, HARD = 100_000, 150_000
BASE = 20_000
SCOPED_PROMPT = "Brief for round example, stage N4, role build; round folder /work"

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    # A Muse subagent's record lies two session ids deep, which passes Windows' 260
    # characters under the default folder of a test's home.
    monkeypatch.setenv("MUSE_SESSIONS_DIR", str(tmp_path / "m"))
    ceiling.reset()
    yield
    ceiling.reset()


class Grok:
    """A Grok parent session and its subagent, a session of its own tied to the parent by
    `subagents/<child>/meta.json`; the test grows the child's size call by call."""

    def __init__(self, prompt: str = "look into the build"):
        root = Path(sessions.root("grok"))
        self.parent = GrokSession(root, session_id=PARENT)
        self.parent.user("go")
        self.parent.write()
        self.child = GrokSession(root, session_id=CHILD)
        self.child.user(prompt)
        self.child.write()
        tie = self.parent.path.parent / "subagents" / CHILD / "meta.json"
        tie.parent.mkdir(parents=True)
        tie.write_text(json.dumps({"parent_session_id": PARENT, "child_session_id": CHILD,
                                   "status": "running"}), encoding="utf-8")

    def context(self, tokens: int | None) -> None:
        """One tool call of the child, carrying `tokens` as Grok writes a call's size."""
        self.child.tool_call("run_terminal_command", {"command": "ls"}, turn_id="p1")
        if tokens is not None:
            line = json.loads(self.child.lines[-1])
            line["params"]["_meta"]["totalTokens"] = tokens
            self.child.lines[-1] = json.dumps(line, separators=(",", ":"))
        self.child.flush()

    def turn_end(self, input_tokens: int) -> None:
        self.child.turn_end("p1", usage=grok_usage(input_tokens=input_tokens))
        self.child.flush()

    @staticmethod
    def acp_call(tool, tool_input, *, cwd, agent=True):
        """A call as turns' ACP host gives it: the parent's session, the child as agent."""
        return turns.ToolCall("grok", PARENT, CHILD if agent else None, tool, "call-1",
                              tool_input, str(cwd), None, {})


class Muse:
    """A Muse parent session and the subagent its `child_session_bound` line names."""

    def __init__(self, *, bound: bool = True, child: bool = True,
                 prompt: str = "look into the build"):
        root = Path(sessions.root("muse"))
        self.parent = MuseSession(root, session_id=M_PARENT)
        self.parent.head()
        self.parent.user("go")
        if bound:
            self.parent.add_raw(json.dumps({
                "id": "record-bound", "recorded_at": 1, "record_type": "event",
                "payload_type": "subagent.control.child_session_bound",
                "payload_schema_version": 1,
                "payload": {"kind": "subagent_control", "record": {
                    "kind": "child_session_bound", "subagent_id": M_AGENT,
                    "child_session_id": M_CHILD, "storage_layout": "nested_session_v1"}}}))
        self.parent.write()
        self.child = MuseSession(root, session_id=M_CHILD)
        self.child.path = self.parent.path.parent / "subagent" / M_CHILD / "session.jsonl"
        if not child:
            return
        self.child.head()
        self.child.user(prompt)
        self.child.write()

    def context(self, tokens: int) -> None:
        self.child.model_completed(run_id="run-1", usage=muse_usage(
            input_tokens=tokens, cache_read=0, cache_write=0))
        self.child.flush()

    @staticmethod
    def call(tool, tool_input, *, cwd, agent=True):
        return turns.ToolCall("muse", M_PARENT, M_AGENT if agent else None, tool, "call-1",
                              tool_input, str(cwd), None, {})


@pytest.fixture
def work(tmp_path):
    notes = tmp_path / "work" / "handoff"
    notes.mkdir(parents=True)
    write_config(f"[ceiling]\nenabled = true\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n"
                 f"handoff_roots = [{toml_string(notes)}]\n")
    return SimpleNamespace(dir=tmp_path / "work", notes=notes, outside=tmp_path / "else")


def runner(harness: str):
    """turns' own runner for `harness`, as the endpoint holds it."""
    run = importlib.import_module("moxi_turns.guards.run")
    made = run.GuardRunner(harness, settings=lambda: ([], 3000), record=lambda *a: None,
                           clear=lambda *a: None)
    made.reload()
    return made


def asked(harness: str, call):
    """`call` as the endpoint asks it: the guards that cover it, then their answer."""
    decide = importlib.import_module("moxi_turns.guards.run").decide
    run = runner(harness)
    try:
        decision = decide(run.entries, call.tool, call.agent_id, call.input)
        if "usage.ceiling" not in decision.ask:
            return None
        return run.ask(call, decision.ask)
    finally:
        run.close()


def grok_hook(tool, tool_input, *, cwd, child=True):
    """A call through turns' Grok ping, as the hook in Grok's own folder runs it: a
    subagent's payload names the child as its own session. The ping's answer, read."""
    guards_ping = importlib.import_module("moxi_turns.guards_ping")
    data = {"session_id": CHILD if child else PARENT, "cwd": str(cwd), "tool_name": tool,
            "tool_input": tool_input, "tool_use_id": "call-1",
            "transcript_path": "/nowhere/updates.jsonl"}
    if child:
        data["subagentType"] = "general-purpose"
    ping = guards_ping.GrokPing()
    line = ping.judge(ping.fields(data))
    ping.guards.close()
    if not line:
        return {}
    return json.loads(line)["hookSpecificOutput"]


# --- Grok: the bands, over ACP and through Grok's own hook --------------------------------

GROK_WRAP_UP = [
    ("run_terminal_command", {"command": "git status --short"}),
    ("Shell", {"command": "git commit -a -m 'the work'"}),
    ("write", {"file_path": "handoff/report.md", "content": "done"}),
    ("search_replace", {"file_path": "handoff/report.md", "old_string": "a",
                        "new_string": "b"}),
]


def grok_refused(work):
    other = str(work.outside / "report.md")
    return [
        ("run_terminal_command", {"command": "pytest -q"}),
        ("write", {"file_path": other, "content": "x"}),
        ("search_replace", {"file_path": str(work.notes / "report.txt"),
                            "old_string": "", "new_string": "x"}),
        ("read_file", {"file_path": "handoff/report.md"}),
        ("monitor", {"command": "git status --short"}),
        ("Write", {"file_path": "handoff/report.md", "content": "x"}),
        ("Bash", {"command": "git status --short"}),
    ]


def test_a_grok_subagent_over_acp_is_warned_once_refused_and_may_hand_off(work):
    g = Grok()
    g.context(BASE)
    assert asked("grok", g.acp_call("run_terminal_command", {"command": "ls"},
                                    cwd=work.dir)).lines == ()
    g.context(BASE + WARN)
    warned = asked("grok", g.acp_call("run_terminal_command", {"command": "ls"},
                                      cwd=work.dir))
    assert warned.deny is None and len(warned.lines) == 1
    again = asked("grok", g.acp_call("run_terminal_command", {"command": "ls"},
                                     cwd=work.dir))
    assert again.deny is None and again.lines == ()
    g.context(BASE + HARD)
    for tool, tool_input in GROK_WRAP_UP:
        got = asked("grok", g.acp_call(tool, tool_input, cwd=work.dir))
        assert got.deny is None and got.breaks == (), (tool, got)
    for tool, tool_input in grok_refused(work):
        got = asked("grok", g.acp_call(tool, tool_input, cwd=work.dir))
        assert got.deny, (tool, tool_input)
    got = asked("grok", g.acp_call("Write", {"file_path": "handoff/report.md"},
                                   cwd=work.dir))
    assert "Grok's Write is not a wrap-up operation" in got.deny


def test_a_grok_subagent_through_groks_own_hook_is_judged_the_same(work):
    g = Grok()
    g.context(BASE)
    assert grok_hook("run_terminal_command", {"command": "ls"}, cwd=work.dir) == {}
    g.context(BASE + WARN)
    warned = grok_hook("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    assert "permissionDecision" not in warned and warned["additionalContext"]
    assert grok_hook("run_terminal_command", {"command": "ls"}, cwd=work.dir) == {}
    g.context(BASE + HARD)
    for tool, tool_input in GROK_WRAP_UP:
        assert grok_hook(tool, tool_input, cwd=work.dir) == {}, tool
    for tool, tool_input in grok_refused(work):
        got = grok_hook(tool, tool_input, cwd=work.dir)
        assert got.get("permissionDecision") == "deny", (tool, tool_input)


def test_a_grok_subagent_warned_over_acp_is_not_warned_again_by_the_hook(work):
    g = Grok()
    g.context(BASE)
    g.context(BASE + WARN)
    assert len(asked("grok", g.acp_call("run_terminal_command", {"command": "ls"},
                                        cwd=work.dir)).lines) == 1
    ceiling.reset()                          # the hook is a process of its own
    assert grok_hook("run_terminal_command", {"command": "ls"}, cwd=work.dir) == {}
    assert sorted(p.name for p in ceiling.state_dir().iterdir()) == [CHILD]


def test_a_grok_main_agents_call_is_never_judged(work):
    g = Grok()
    g.parent.tool_call("run_terminal_command", {"command": "ls"}, turn_id="p0")
    g.parent.flush()
    g.context(BASE)
    g.context(BASE + HARD)
    main = g.acp_call("run_terminal_command", {"command": "pytest -q"}, cwd=work.dir,
                      agent=False)
    assert asked("grok", main) is None
    assert ceiling.judge(main) is None
    assert grok_hook("run_terminal_command", {"command": "pytest -q"}, cwd=work.dir,
                     child=False) == {}


def test_a_grok_turns_sum_changes_no_verdict(work):
    g = Grok()
    g.context(BASE)
    g.turn_end(5_000_000)
    g.context(BASE + 10)
    call = g.acp_call("run_terminal_command", {"command": "pytest -q"}, cwd=work.dir)
    assert ceiling.judge(call) is None
    g.turn_end(9_000_000)
    assert ceiling.judge(call) is None


def test_a_grok_subagent_with_no_call_yet_runs(work):
    Grok()
    call = Grok.acp_call("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    assert ceiling.judge(call) is None


# --- Grok: the failed checks ---------------------------------------------------------------

def test_a_grok_subagent_whose_record_is_not_found_is_a_failed_check(work):
    call = Grok.acp_call("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    with pytest.raises(ceiling.Unchecked, match=f"Grok agent {CHILD}'s own record: no "
                                                f"session {CHILD} found in grok"):
        ceiling.judge(call)
    got = asked("grok", call)
    assert got.deny is None and [(b.id, b.log_only) for b in got.breaks] == [
        ("usage.ceiling", True)]


def test_a_grok_record_with_calls_and_no_size_is_a_failed_check(work):
    g = Grok()
    g.context(None)
    g.context(None)
    call = g.acp_call("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    with pytest.raises(sessions.Unreadable, match="its tool calls carry no size"):
        ceiling.judge(call)


def test_a_grok_subagent_a_scope_matches_with_the_plain_marks_at_0_is_a_failed_check(
        work, tmp_path):
    write_config('[ceiling]\nenabled = true\n[[ceiling.scopes]]\nname = "build"\n'
                 'match = "Brief for round .+, stage N4, role build"\n'
                 'warn_at = "1x"\nstop_at = "1.5x"\n')
    g = Grok(SCOPED_PROMPT)
    g.context(BASE)
    call = g.acp_call("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    with pytest.raises(ceiling.Unchecked,
                       match="scopes can't be worked out on Grok while a turn runs"):
        ceiling.judge(call)


def test_a_grok_subagent_no_scope_matches_with_the_plain_marks_at_0_runs(work):
    write_config('[ceiling]\nenabled = true\n[[ceiling.scopes]]\nname = "build"\n'
                 'match = "Brief for round .+, stage N4, role build"\n'
                 'warn_at = "1x"\nstop_at = "1.5x"\n')
    g = Grok("look into the build")
    g.context(BASE)
    g.context(BASE + 10 * HARD)
    assert ceiling.judge(g.acp_call("run_terminal_command", {"command": "ls"},
                                    cwd=work.dir)) is None


def test_a_grok_subagent_a_scope_matches_is_judged_by_the_plain_marks(work):
    write_config(f'[ceiling]\nenabled = true\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n'
                 '[[ceiling.scopes]]\nname = "build"\n'
                 'match = "Brief for round .+, stage N4, role build"\n'
                 'warn_at = "1x"\nstop_at = "1.5x"\n')
    g = Grok(SCOPED_PROMPT)
    g.context(BASE)
    g.turn_end(5_000_000)
    g.context(BASE + WARN)
    call = g.acp_call("run_terminal_command", {"command": "ls"}, cwd=work.dir)
    assert isinstance(ceiling.judge(call), turns.Allow)
    g.context(BASE + HARD)
    assert isinstance(ceiling.judge(call), turns.Deny)


# --- Muse -------------------------------------------------------------------------------------

def test_a_muse_subagent_is_warned_once_refused_and_may_hand_off(work):
    m = Muse()
    m.context(BASE)
    assert asked("muse", m.call("bash", {"command": "ls"}, cwd=work.dir)).lines == ()
    m.context(BASE + WARN)
    warned = asked("muse", m.call("bash", {"command": "ls"}, cwd=work.dir))
    assert warned.deny is None and len(warned.lines) == 1
    assert asked("muse", m.call("bash", {"command": "ls"}, cwd=work.dir)).lines == ()
    m.context(BASE + HARD)
    md, other = str(work.notes / "report.md"), str(work.outside / "report.md")
    wrap_up = [
        ("bash", {"command": "git status --short"}),
        ("bash", {"command": "git commit -a -m 'the work'", "workdir": str(work.dir)}),
        ("write_file", {"path": md, "content": "done"}),
        ("edit_file", {"path": "handoff/report.md", "old_string": "a", "new_string": "b"}),
    ]
    refused = [
        ("bash", {"command": "pytest -q"}),
        ("bash", {"command": "git status --short", "workdir": str(work.outside)}),
        ("powershell", {"command": "git status --short"}),
        ("write_file", {"path": other, "content": "x"}),
        ("read_file", {"path": md}),
        ("Bash", {"command": "git status --short"}),
        ("Edit", {"file_path": md, "old_string": "a", "new_string": "b"}),
    ]
    for tool, tool_input in wrap_up:
        got = asked("muse", m.call(tool, tool_input, cwd=work.dir))
        assert got.deny is None and got.breaks == (), (tool, got)
    for tool, tool_input in refused:
        assert asked("muse", m.call(tool, tool_input, cwd=work.dir)).deny, tool_input
    got = asked("muse", m.call("Bash", {"command": "ls"}, cwd=work.dir))
    assert "Muse's Bash is not a wrap-up operation" in got.deny


def test_a_muse_main_agents_call_is_never_judged(work):
    m = Muse()
    m.context(BASE)
    m.context(BASE + HARD)
    main = m.call("bash", {"command": "pytest -q"}, cwd=work.dir, agent=False)
    assert asked("muse", main) is None
    assert ceiling.judge(main) is None


def test_a_muse_subagent_in_no_record_yet_runs(work):
    Muse(bound=False, child=False)
    assert ceiling.judge(Muse.call("bash", {"command": "pytest -q"}, cwd=work.dir)) is None


# --- the hand-off, by each harness's names ------------------------------------------------

def test_view_reads_muses_tools_as_the_allowlists():
    view = allowlist.view
    assert view("muse", "bash", {"command": "ls", "workdir": "/w", "timeout": 5}) == (
        "Bash", {"command": "ls", "workdir": "/w"})
    assert view("muse", "bash", {"command": "ls"}) == ("Bash", {"command": "ls"})
    assert view("muse", "write_file", {"path": "a.md", "content": "x"}) == (
        "Write", {"file_path": "a.md"})
    assert view("muse", "edit_file", {"path": "a.md"}) == ("Edit", {"file_path": "a.md"})
    assert view("muse", "read_file", {"path": "a.md"}) == ("read_file", {"path": "a.md"})
    assert view("muse", "powershell", {"command": "ls"}) == (
        "powershell", {"command": "ls"})
    for tool in ("Bash", "Edit", "Read", "Write", "apply_patch"):
        assert view("muse", tool, {"x": 1}) == (f"Muse's {tool}", {"x": 1})


def test_view_reads_groks_tools_as_the_allowlists():
    view = allowlist.view
    for shell in ("run_terminal_command", "Shell"):
        assert view("grok", shell, {"command": "ls", "workdir": "/w"}) == (
            "Bash", {"command": "ls"})
    assert view("grok", "write", {"file_path": "a.md", "content": "x"}) == (
        "Write", {"file_path": "a.md"})
    assert view("grok", "search_replace", {"file_path": "a.md", "old_string": ""}) == (
        "Edit", {"file_path": "a.md"})
    assert view("grok", "read_file", {"file_path": "a.md"}) == (
        "read_file", {"file_path": "a.md"})
    for tool in ("Bash", "Edit", "Read", "Write", "apply_patch"):
        assert view("grok", tool, {"x": 1}) == (f"Grok's {tool}", {"x": 1})
    # Each harness's names are read under that harness alone.
    assert view("claude", "write", {"file_path": "a.md"}) == ("write", {"file_path": "a.md"})
    assert view("codex", "write_file", {"path": "a.md"}) == ("write_file", {"path": "a.md"})


def test_powershell_on_muse_is_refused_past_the_mark(tmp_path):
    tool, tool_input = allowlist.view("muse", "powershell",
                                      {"command": "git status --short"})
    ok, why = allowlist.allowed(tool, tool_input, str(tmp_path), handoff_roots=(),
                                work_roots=())
    assert not ok and why == "powershell is not a wrap-up operation"


# --- what turns says of the ceiling on Grok and Muse ----------------------------------------

@pytest.mark.parametrize("harness", ["grok", "muse"])
def test_the_entry_alone_ends_the_launch_line_and_the_doctors_no_call(harness):
    from moxi_usage.guards import GUARDS

    host_class = importlib.import_module("moxi_turns.acp.host").AcpHost
    loader = importlib.import_module("moxi_turns.guards")
    entry_for = importlib.import_module("moxi_turns.guards.run").entry_for
    on = loader.On(loader.Found("usage.ceiling", GUARDS[0], "module", module="usage"),
                   ("switch",))
    host = SimpleNamespace(name=harness,
                           guards=SimpleNamespace(loaded=loader.Loaded(on=(on,))))
    assert host_class._not_covering(host) == []
    assert entry_for(on, harness, 3000) is not None
    copilot = SimpleNamespace(name="copilot", guards=host.guards)
    assert host_class._not_covering(copilot) == ["usage.ceiling"]
    assert entry_for(on, "copilot", 3000) is None
