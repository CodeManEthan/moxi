"""The worker ceiling's code on GitHub Copilot CLI, with the guard's `copilot` entry put in
by the test: the guard ships none, so turns asks the ceiling about no Copilot call and its
host says the ceiling doesn't cover Copilot. With the entry, a helper whose made record
grows gets the warning once, is refused past the hard mark and can then commit and write,
edit and read its hand-off file, by Copilot's own fields; the main agent is never judged,
and a helper's helper is judged by its own size. A Copilot helper has no file of its own:
its size is the input of its newest usage line in its session's one file, found through
the session's `subagents()` and its helpers'. Records are sessions' own Copilot writer;
calls go through turns' runner, as the endpoint runs them."""

import dataclasses
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

from moxi import modules
from moxi_sessions import api as sessions
from moxi_usage import allowlist, ceiling, guards

from conftest import write_config

CopilotSession = sessions.testing.CopilotSession

WARN, HARD = 100_000, 150_000
BASE = 20_000

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh():
    ceiling.reset()
    yield
    ceiling.reset()


@pytest.fixture
def covered(monkeypatch):
    """The guard with a `copilot` entry, which usage doesn't ship."""
    ceiling_guard, *rest = guards.GUARDS
    monkeypatch.setattr(guards, "GUARDS", (dataclasses.replace(
        ceiling_guard, calls={**ceiling_guard.calls, "copilot": ("*",)}), *rest))


@pytest.fixture
def work(tmp_path):
    notes = tmp_path / "work" / "handoff"
    notes.mkdir(parents=True)
    write_config(f"[ceiling]\nenabled = true\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n"
                 f"handoff_roots = [{toml_string(notes)}]\n")
    return SimpleNamespace(dir=tmp_path / "work", notes=notes, outside=tmp_path / "else")


def task(name):
    return ("task", {"description": name, "prompt": f"do {name}",
                     "agent_type": "general-purpose", "name": name})


class Copilot:
    """A Copilot session whose main agent starts helper `kid`, which can start `grand`;
    the test grows each agent's size model call by model call."""

    def __init__(self):
        self.s = CopilotSession(Path(sessions.root("copilot")))
        self.s.start()
        self.s.model_change()
        self.s.user("go")
        kid_call = self.s.model_call(input_tokens=BASE, tool=task("kid"))
        self.kid = self.s.subagent(kid_call, "kid")
        self.s.user("do kid", agent=self.kid, source=f"agent-{self.s.session_id}")
        self.grand: str | None = None
        self.s.write()

    def context(self, tokens, *, agent=None):
        """One model call of `agent` (the helper `kid` when None), of `tokens` input."""
        self.s.model_call(agent=agent or self.kid, input_tokens=tokens,
                          tool=("bash", {"command": "ls"}))
        self.s.flush()

    def start_grand(self, tokens):
        grand_call = self.s.model_call(agent=self.kid, input_tokens=tokens,
                                       tool=task("grand"))
        self.grand = self.s.subagent(grand_call, "grand", parent=self.kid)
        self.s.user("do grand", agent=self.grand, source=f"agent-{self.kid}")
        self.s.flush()

    def call(self, tool, tool_input, *, cwd, agent=""):
        """A call as turns' host gives it: the session, and the helper as agent (`kid`
        unless named; None for the main agent)."""
        return turns.ToolCall("copilot", self.s.session_id,
                              self.kid if agent == "" else agent, tool, "call-1",
                              tool_input, str(cwd), None, {})


def asked(call):
    """`call` as the endpoint asks it: the guards that cover it, then their answer."""
    run = importlib.import_module("moxi_turns.guards.run")
    made = run.GuardRunner("copilot", settings=lambda: ([], 3000), record=lambda *a: None,
                           clear=lambda *a: None)
    made.reload()
    try:
        decision = run.decide(made.entries, call.tool, call.agent_id, call.input)
        if "usage.ceiling" not in decision.ask:
            return None
        return made.ask(call, decision.ask)
    finally:
        made.close()


def wrap_up(work):
    md = str(work.notes / "report.md")
    return [
        ("Bash", {"command": "git status --short", "description": "status"}),
        ("Bash", {"command": "git commit -a -m 'the work'"}),
        ("Write", {"path": md, "file_text": "done"}),
        ("Edit", {"path": "handoff/report.md", "old_str": "a", "new_str": "b"}),
        ("Read", {"path": md, "limit": 50}),
    ]


def refused(work):
    md, other = str(work.notes / "report.md"), str(work.outside / "report.md")
    return [
        ("Bash", {"command": "pytest -q"}),
        ("Write", {"path": other, "file_text": "x"}),
        ("Edit", {"path": str(work.notes / "report.txt"), "old_str": "", "new_str": "x"}),
        ("Write", {"file_path": md, "file_text": "x"}),
        ("Read", {"path": md}),
        ("Grep", {"pattern": "x", "path": md}),
        ("Glob", {"pattern": "*.md"}),
        ("task", {"description": "more", "prompt": "do more"}),
    ]


# --- the bands --------------------------------------------------------------------------

def test_a_helper_is_warned_once_refused_and_may_hand_off(work, covered):
    c = Copilot()
    c.context(BASE)
    assert asked(c.call("Bash", {"command": "ls"}, cwd=work.dir)).lines == ()
    c.context(BASE + WARN)
    warned = asked(c.call("Bash", {"command": "ls"}, cwd=work.dir))
    assert warned.deny is None and len(warned.lines) == 1
    again = asked(c.call("Bash", {"command": "ls"}, cwd=work.dir))
    assert again.deny is None and again.lines == ()
    c.context(BASE + HARD)
    for tool, tool_input in wrap_up(work):
        got = asked(c.call(tool, tool_input, cwd=work.dir))
        assert got.deny is None and got.breaks == (), (tool, got)
    for tool, tool_input in refused(work):
        got = asked(c.call(tool, tool_input, cwd=work.dir))
        assert got.deny, (tool, tool_input)
    got = asked(c.call("Write", {"file_text": "x"}, cwd=work.dir))
    assert "no file_path" in got.deny


def test_the_main_agent_is_never_judged(work, covered):
    c = Copilot()
    c.context(BASE)
    c.context(BASE + HARD)
    c.s.model_call(input_tokens=BASE + 2 * HARD, tool=("bash", {"command": "ls"}))
    c.s.flush()
    main = c.call("Bash", {"command": "pytest -q"}, cwd=work.dir, agent=None)
    assert asked(main) is None
    assert ceiling.judge(main) is None


def test_a_helpers_helper_is_judged_by_its_own_size(work, covered):
    c = Copilot()
    c.context(BASE)
    c.start_grand(BASE + HARD)
    kid = c.call("Bash", {"command": "pytest -q"}, cwd=work.dir)
    assert asked(kid).deny
    c.context(BASE, agent=c.grand)
    grand = c.call("Bash", {"command": "pytest -q"}, cwd=work.dir, agent=c.grand)
    assert asked(grand).lines == () and asked(grand).deny is None
    c.context(BASE + WARN, agent=c.grand)
    warned = asked(grand)
    assert warned.deny is None and len(warned.lines) == 1
    c.context(BASE + HARD, agent=c.grand)
    assert asked(grand).deny
    assert sorted(p.name for p in (ceiling.state_dir() / c.s.session_id).iterdir()) == sorted(
        [c.kid, c.grand])


def test_a_helper_with_no_model_call_yet_runs(work, covered):
    c = Copilot()
    assert ceiling.judge(c.call("Bash", {"command": "pytest -q"}, cwd=work.dir)) is None


def test_a_helper_not_in_the_file_yet_runs(work, covered):
    c = Copilot()
    call = c.call("Bash", {"command": "pytest -q"}, cwd=work.dir, agent="agent-9999")
    assert ceiling.judge(call) is None


# --- the hand-off, by Copilot's names ------------------------------------------------------

def test_view_reads_copilots_tools_by_their_own_fields():
    view = allowlist.view
    assert view("copilot", "Bash", {"command": "ls", "description": "d", "mode": "sync"}) == (
        "Bash", {"command": "ls"})
    assert view("copilot", "Write", {"path": "a.md", "file_text": "x"}) == (
        "Write", {"file_path": "a.md"})
    assert view("copilot", "Edit", {"path": "a.md", "old_str": "", "new_str": "x"}) == (
        "Edit", {"file_path": "a.md"})
    assert view("copilot", "Read", {"path": "a.md", "limit": 5, "offset": 2}) == (
        "Read", {"file_path": "a.md", "limit": 5, "offset": 2})
    for tool in ("Write", "Edit", "Read"):
        assert view("copilot", tool, {"file_path": "a.md"}) == (tool, {})
    for tool in ("Grep", "Glob", "task", "apply_patch"):
        assert view("copilot", tool, {"x": 1}) == (tool, {"x": 1})
    # Copilot's names are read under Copilot alone
    assert view("claude", "Write", {"path": "a.md"}) == ("Write", {"path": "a.md"})


# --- what turns says of the ceiling on Copilot ----------------------------------------------

def test_without_the_entry_the_call_is_not_asked_about_and_the_host_says_so(work):
    c = Copilot()
    c.context(BASE)
    c.context(BASE + HARD)
    assert "copilot" not in guards.GUARDS[0].calls
    assert asked(c.call("Bash", {"command": "pytest -q"}, cwd=work.dir)) is None
    host_class = importlib.import_module("moxi_turns.acp.host").AcpHost
    loader = importlib.import_module("moxi_turns.guards")
    entry_for = importlib.import_module("moxi_turns.guards.run").entry_for
    on = loader.On(loader.Found("usage.ceiling", guards.GUARDS[0], "module", module="usage"),
                   ("switch",))
    host = SimpleNamespace(name="copilot",
                           guards=SimpleNamespace(loaded=loader.Loaded(on=(on,))))
    assert host_class._not_covering(host) == ["usage.ceiling"]
    assert entry_for(on, "copilot", 3000) is None
