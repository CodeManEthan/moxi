"""The worker ceiling: usage's guard for turns, its judge, its markers, its switch and
install choice, and the `marks` doctor row's warning. Calls are turns' own `ToolCall`
where turns' answers matter, and plain objects shaped like it elsewhere; transcripts are
sessions' builders; turns' guard loader reads the installed entry points."""

import importlib
import json
import logging
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import short_dir, timed_slack, toml_string

from moxi import modules
from moxi.config import ConfigError
from moxi.paths import Layout
from moxi.units import switch_problem
from moxi_sessions import api as sessions
from moxi_usage import ceiling, cli, doctor, settings, thresholds

from conftest import write_config

ClaudeTranscript = sessions.testing.ClaudeTranscript
CodexRollout = sessions.testing.CodexRollout
spawn_meta = sessions.testing.spawn_meta
token_usage = sessions.testing.token_usage
usage = sessions.testing.usage

SESSION = "0190b000-0000-7000-8000-0000000004c1"
AGENT = "a0190b00000004c1"
THREAD = "0190c000-0000-7000-8000-0000000004c2"
MODEL = "claude-opus-5-5"
#: The ceiling's own limit for a git asked for HEAD, which the `worktree` fixture lengthens.
HEAD_READ_S = ceiling.HEAD_READ_S
WARN, HARD = 100_000, 150_000
THRESHOLDS = f"[ceiling]\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n"
NOW = 1793400000.0

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh():
    ceiling.reset()
    yield
    ceiling.reset()


def loader():
    """turns' guard loader, which turns' own endpoint runs."""
    return importlib.import_module("moxi_turns.guards")


def write_turns_config(text: str) -> None:
    path = Layout("turns").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class Agent:
    """A Claude session with one subagent whose context the test sets call by call."""

    def __init__(self, agent_id=AGENT, *, first_prompt="look", model=MODEL):
        self.model = model
        self.t = ClaudeTranscript(Path(sessions.root("claude")), session_id=SESSION)
        self.t.user("go")
        self.t.assistant("ok", usage=usage(input_tokens=10_000, cache_read=0, cache_write=0),
                         model=MODEL)
        self.agent_id = agent_id
        self.child = self.t.subagent(agent_id)
        self.first_prompt = first_prompt

    def context(self, tokens):
        self.child.user(self.first_prompt or "look")
        self.first_prompt = None
        self.child.assistant("found", usage=usage(input_tokens=tokens - 10, cache_read=10,
                                                  cache_write=0), model=self.model)
        self.t.write()

    def call(self, tool="Grep", tool_input=None, *, cwd="/work/project", agent_id=None,
             turns_call=False):
        fields = dict(harness="claude", session_id=SESSION,
                      agent_id=self.agent_id if agent_id is None else agent_id, tool=tool,
                      tool_use_id="toolu_1", input=tool_input or {}, cwd=cwd,
                      record_path=str(self.t.path), env={})
        if turns_call:
            return turns.ToolCall(**fields)
        return SimpleNamespace(**fields, prompts=())


def started(base=20_000):
    """An agent whose first request is `base` tokens."""
    a = Agent()
    a.context(base)
    return a


# --- the declaration --------------------------------------------------------------------

def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_usage.guards import GUARDS

    assert [g.name for g in GUARDS] == ["ceiling", "stop"]
    g = GUARDS[0]
    assert isinstance(g, turns.Guard)
    assert (g.name, g.who, g.judge, g.switch, g.on_error) == (
        "ceiling", "agents", "moxi_usage.ceiling:judge", "ceiling.enabled", "allow")
    assert g.calls == {"antigravity": ("*",), "claude": ("*",), "codex": ("*",),
                       "grok": ("*",), "muse": ("*",), "opencode": ("*",)}
    assert g.problems() == []


def test_the_switch_passes_the_cores_check_and_is_the_install_question():
    assert switch_problem(settings.schema(), "ceiling.enabled") is None
    found = modules.load("usage")
    assert found.ok, found.reason
    text = found.questions["ceiling.enabled"]
    assert text.startswith("the worker ceiling (") and text.endswith(")")
    assert "\n" not in text


# --- the four states of the rule --------------------------------------------------------

def test_off_with_thresholds_set_the_guard_does_not_run():
    write_config(THRESHOLDS)
    got = loader().load(on=[])
    assert got.get("usage.ceiling") is None
    assert "usage.ceiling" in [f.id for f in got.off]
    assert not [p for p in got.problems if p.id.startswith("usage")]
    assert doctor.marks_row(now=NOW).state == "ok"


def test_on_by_the_switch_with_both_thresholds_the_ceiling_acts():
    write_config(THRESHOLDS + "enabled = true\n")
    on = loader().load(on=[]).get("usage.ceiling")
    assert on is not None and on.by == ("switch",)
    a = started()
    a.context(20_000 + WARN)
    assert isinstance(ceiling.judge(a.call()), turns.Allow)
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    assert doctor.marks_row(now=NOW).state == "ok"


@pytest.mark.parametrize("config", [
    "[ceiling]\nenabled = true\nwarn_tokens = 100000\n",
    "[ceiling]\nenabled = true\nhard_tokens = 150000\n",
    "[ceiling]\nenabled = true\n",
])
def test_on_with_a_threshold_at_zero_every_call_is_allowed_and_marks_warns(config):
    write_config(config)
    a = started()
    a.context(5_000_000)
    for tool in ("Grep", "Bash", "Agent"):
        assert ceiling.judge(a.call(tool, {"command": "rm -rf x"})) is None
    assert not ceiling.state_dir().exists()
    row = doctor.marks_row(now=NOW)
    assert row.state == "warn"
    assert "the worker ceiling is on (ceiling.enabled)" in row.detail
    assert "allows every call" in row.detail
    assert (row.problem, row.fix_words, row.fix_command) == (
        "The worker ceiling is on, but a limit of 0 lets every call through",
        "Set both limits above 0: moxi config set usage ceiling.warn_tokens <tokens> and "
        "moxi config set usage ceiling.hard_tokens <tokens>", None)


def test_on_by_turns_list_alone_the_ceiling_acts_and_marks_warns_without_thresholds():
    write_turns_config('[guards]\nrun = ["usage.ceiling"]\n')
    on = loader().load().get("usage.ceiling")
    assert on is not None and on.by == ("list",)
    row = doctor.marks_row(now=NOW)
    assert row.state == "warn" and "on (turns' guards.run)" in row.detail
    write_config(THRESHOLDS)                 # ceiling.enabled stays false
    assert doctor.marks_row(now=NOW).state == "ok"
    a = started()
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


def test_marks_reads_only_ceiling_on_when_turns_is_absent(monkeypatch):
    write_turns_config('[guards]\nrun = ["usage.ceiling"]\n')
    monkeypatch.setattr(modules, "available", lambda name: name != "turns")
    assert doctor.marks_row(now=NOW).state == "ok"
    write_config("[ceiling]\nenabled = true\n")
    assert doctor.marks_row(now=NOW).state == "warn"


# --- first-prompt scopes ---------------------------------------------------------------

def scope_config(*, default=False, window=None, at_commit=None):
    fixed = f"warn_tokens = 500000\nhard_tokens = 600000\n" if default else ""
    switch = "" if at_commit is None else f"stop_at_commit = {str(at_commit).lower()}\n"
    model = "" if window is None else f'''\n[[model]]
id = "{MODEL}"
window = {window}
'''
    return f'''[ceiling]
enabled = true
{fixed}[[ceiling.scopes]]
name = "build"
match = "Brief for round .+, stage N4, role (?:build|fix); round folder (?P<root>\\\\S+)"
warn_at = "1x"
stop_at = "1.5x"
allow_commands = [["make", "handoff"]]
{switch}{model}'''


def scoped(root, *, prompt=None, model=MODEL):
    line = prompt or f"Brief for round example, stage N4, role build; round folder {root}"
    a = Agent(first_prompt=line, model=model)
    for _ in range(4):
        a.context(40_000)
    assert ceiling.judge(a.call()) is None
    return a


def scope_at(mark_name):
    agent = ceiling._agent("claude", SESSION, AGENT)
    candidate = thresholds.point(agent.fold, marks=(mark_name,)).marks[mark_name].tokens
    for _ in range(20):
        future = agent.fold.copy()
        future.add(thresholds.Call(candidate, cache_read=10, write_5m=0, write_1h=0,
                                   model=MODEL))
        limit = thresholds.point(future, marks=(mark_name,)).marks[mark_name].tokens
        if candidate >= limit:
            return candidate
        candidate = limit
    raise AssertionError("scope threshold did not settle")


def test_a_matching_scope_takes_live_marks_commands_and_its_captured_root(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    a.context(scope_at("1x"))
    assert isinstance(ceiling.judge(a.call(turns_call=True)), turns.Allow)
    a.context(scope_at("1.5x"))
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    assert ceiling.judge(a.call("Write", {"file_path": str(root / "build-report.md"),
                                           "content": "state: left"})) is None
    assert ceiling.judge(a.call("Bash", {"command": "make handoff"})) is None


def test_a_scope_matches_only_from_a_lines_start_and_an_unmatched_agent_keeps_default(tmp_path):
    write_config(scope_config(default=True))
    quoted = f"Someone quoted Brief for round x, stage N4, role build; round folder {tmp_path}"
    a = scoped(tmp_path, prompt=quoted)
    a.context(640_000)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    assert ceiling._agent("claude", SESSION, AGENT).scope is None


def test_a_scopes_batch_reads_the_model_table_once_and_the_next_call_reads_it_again(
        tmp_path, monkeypatch):
    from moxi_usage import models

    write_config(scope_config())
    reads, real = [], models.table
    monkeypatch.setattr(models, "table", lambda env=None: reads.append(1) or real(env))
    a = scoped(tmp_path)                                   # four requests, one call
    assert len(reads) == 1
    a.context(40_000)
    a.context(40_000)
    assert ceiling.judge(a.call()) is None
    assert len(reads) == 2


@pytest.mark.parametrize("root", ["relative/report", "missing/report"])
def test_a_relative_or_missing_scope_root_is_not_a_hand_off_root(tmp_path, root):
    captured = root if root.startswith("relative") else str(tmp_path / root)
    write_config(scope_config())
    scoped(captured)
    assert ceiling._agent("claude", SESSION, AGENT).handoff_root is None


def test_a_scope_bounds_both_marks_and_uses_the_bound_as_its_hard_mark(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(window=100_000))
    a = scoped(root)
    a.context(90_000)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    assert (ceiling.marker_dir(SESSION, AGENT) / "hard-90000").is_file()


NOBODY = "claude-nobody-9"
STANDING = ("The mark for claude-nobody-9 is estimated from standing ratios; for the real "
            "numbers run moxi usage prices update.")


def estimated_scope_at(mark_name):
    """The least context of the agent's next request at or past its estimated mark, as
    the scope reads it (the stop mark left uncapped by the assumed window)."""
    from moxi_usage import mark

    agent = ceiling._agent("claude", SESSION, AGENT)

    def limit(state):
        point = thresholds.point(state, marks=("1x", "1.5x"))
        mark.bound_thresholds(point, hard_mark="1.5x", reported_window=None)
        return point.marks[mark_name].tokens

    candidate = limit(agent.fold)
    for _ in range(20):
        future = agent.fold.copy()
        future.add(thresholds.Call(candidate, cache_read=10, write_5m=0, write_1h=0,
                                   model=NOBODY))
        if candidate >= limit(future):
            return candidate
        candidate = limit(future)
    raise AssertionError("the estimated scope threshold did not settle")


def test_a_scope_on_an_estimate_warns_and_refuses_with_the_words(tmp_path, monkeypatch):
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)   # g holds still
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root, model=NOBODY)
    warn = estimated_scope_at("1x")
    a.context(warn - 1)
    assert ceiling.judge(a.call()) is None
    a.context(warn)
    warned = ceiling.judge(a.call(turns_call=True))
    assert isinstance(warned, turns.Allow) and warned.line.endswith(f". {STANDING}")
    hard = estimated_scope_at("1.5x")
    a.context(hard - 1)
    assert ceiling.judge(a.call()) is None
    a.context(hard)
    refused = ceiling.judge(a.call())
    assert isinstance(refused, turns.Deny) and f" {STANDING} (" in refused.reason
    marker = json.loads((ceiling.marker_dir(SESSION, AGENT) / f"hard-{hard}").read_text())
    assert marker["estimate"] == {"model": NOBODY, "from": None}
    ceiling.reset()                              # a fresh endpoint reads the marker
    assert f" {STANDING} (" in ceiling.judge(a.call()).reason


def test_a_scope_on_a_priced_model_keeps_its_words_and_marker(tmp_path, monkeypatch):
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    a.context(scope_at("1.5x"))
    refused = ceiling.judge(a.call())
    assert "estimated" not in refused.reason
    found = ceiling.marker_dir(SESSION, AGENT) / f"hard-{scope_at('1.5x')}"
    assert "estimate" not in json.loads(found.read_text())


def test_a_scope_latches_on_a_compaction_past_its_warn_mark(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    a.child.compaction(pre_tokens=scope_at("1x"))
    a.t.write()
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


def test_a_scope_does_not_latch_when_a_below_mark_compaction_precedes_a_request(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    agent = ceiling._agent("claude", SESSION, AGENT)
    warn = thresholds.point(agent.fold, marks=("1x",)).marks["1x"].tokens
    assert warn is not None
    a.child.compaction(pre_tokens=warn - 1)
    a.context(8_000)
    assert ceiling.judge(a.call()) is None
    assert not list(ceiling.marker_dir(SESSION, AGENT).glob("hard-*"))


def git(work, *args):
    import subprocess

    done = subprocess.run(["git", "-C", str(work), "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                           *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture()
def worktree(tmp_path, monkeypatch):
    """A git repository with one commit, read with no user or system git config."""
    empty = tmp_path / "gitconfig"
    empty.write_text("", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # What a read of HEAD decides is tested here, not how soon a busy machine's git answers.
    monkeypatch.setattr(ceiling, "HEAD_READ_S", 30.0)
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q")
    git(work, "commit", "-q", "--allow-empty", "-m", "start")
    return str(work.resolve())


def scoped_call(a, call_id, tokens, cwd):
    """The agent's request of `tokens` making the call `call_id`, and that call."""
    made = a.child.request(usage_block=usage(input_tokens=tokens - 10, cache_read=10,
                                             cache_write=0), model=MODEL)
    made.tool_use("Bash", {"command": "git status"}, call_id=call_id)
    a.t.write()
    return SimpleNamespace(harness="claude", session_id=SESSION, agent_id=AGENT,
                           tool="Grep", tool_use_id=call_id, input={"pattern": "x"},
                           cwd=cwd, record_path=str(a.t.path), env={}, prompts=())


@pytest.mark.parametrize("at_commit", [True, False, None])
def test_a_scope_with_the_commit_switch_latches_at_its_first_commit_past_warn(
        tmp_path, worktree, at_commit):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=at_commit))
    a = scoped(root)
    crossing = scope_at("1x")
    first = ceiling.judge(scoped_call(a, "toolu_x", crossing, worktree))
    assert isinstance(first, turns.Allow)                 # the warning, once
    git(worktree, "commit", "-q", "--allow-empty", "-m", "slice")
    second = ceiling.judge(scoped_call(a, "toolu_y", crossing + 100, worktree))
    if at_commit:
        assert isinstance(second, turns.Deny)
        assert list(ceiling.marker_dir(SESSION, AGENT).glob("hard-*"))
        assert ceiling.judge(a.call("Write", {"file_path": str(root / "build-report.md"),
                                               "content": "state: done"})) is None
    else:
        assert not isinstance(second, turns.Deny)
        assert not list(ceiling.marker_dir(SESSION, AGENT).glob("hard-*"))


def test_a_scope_with_the_switch_and_no_commit_latches_nothing(tmp_path, worktree):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    crossing = scope_at("1x")
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_x", crossing, worktree)),
                      turns.Allow)
    for call_id, tokens in (("toolu_y", crossing + 100), ("toolu_z", crossing + 200)):
        got = ceiling.judge(scoped_call(a, call_id, tokens, worktree))
        assert not isinstance(got, turns.Deny)
    assert not list(ceiling.marker_dir(SESSION, AGENT).glob("hard-*"))


def test_a_scopes_hard_mark_is_decided_before_git_is_asked(
        tmp_path, worktree, monkeypatch):
    from moxi_usage import stop

    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    monkeypatch.setattr(stop, "read_head", lambda *a: pytest.fail("HEAD was read"))
    past = 6 * scope_at("1x")
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_x", past, worktree)), turns.Deny)
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_y", 9_000, worktree)), turns.Deny)


def test_a_scope_whose_git_gives_no_answer_judges_within_its_time_and_keeps_its_baseline(
        tmp_path, worktree, monkeypatch):
    from moxi_usage import guards, stop

    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    crossing = scope_at("1x")
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_x", crossing, worktree)),
                      turns.Allow)
    git(worktree, "commit", "-q", "--allow-empty", "-m", "slice")
    real, limits = stop.read_head, []
    monkeypatch.setattr(ceiling, "HEAD_READ_S", HEAD_READ_S)
    monkeypatch.setattr(stop, "read_head", lambda cwd, limit: limits.append(limit))
    got = ceiling.judge(scoped_call(a, "toolu_y", crossing + 100, worktree))
    assert not isinstance(got, turns.Deny)
    [limit] = limits
    # Windows' clock may not have moved since the check began.
    assert 0 < limit <= HEAD_READ_S + 0.001 < guards.CEILING_DEADLINE_MS / 1000
    monkeypatch.setattr(ceiling, "HEAD_READ_S", 30.0)
    monkeypatch.setattr(stop, "read_head", real)
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_z", crossing + 200, worktree)),
                      turns.Deny)


def test_a_scopes_record_reading_counts_towards_gits_limit(
        tmp_path, worktree, monkeypatch):
    from moxi_usage import stop

    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    call = scoped_call(a, "toolu_x", scope_at("1x"), worktree)
    real, took, limits = sessions.records_since, 0.5, []

    def slow(*args, **options):
        time.sleep(took)
        return real(*args, **options)

    monkeypatch.setattr(ceiling, "HEAD_READ_S", HEAD_READ_S)
    monkeypatch.setattr(sessions, "records_since", slow)
    monkeypatch.setattr(stop, "read_head", lambda cwd, limit: limits.append(limit))
    assert not isinstance(ceiling.judge(call), turns.Deny)
    [limit] = limits
    assert limit <= HEAD_READ_S - took + 0.05             # Windows' clock moves in steps


def test_a_scopes_commit_switch_holds_with_a_process_for_each_call(tmp_path, worktree):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    crossing = scope_at("1x")
    heads = ceiling.marker_dir(SESSION, AGENT) / ceiling.HEADS

    def alone(call_id, tokens):
        ceiling.reset()                                   # each call its own process
        return ceiling.judge(scoped_call(a, call_id, tokens, worktree))

    assert isinstance(alone("toolu_x", crossing), turns.Allow)
    assert json.loads(heads.read_text(encoding="utf-8"))["baselines"]
    assert not isinstance(alone("toolu_y", crossing + 100), turns.Deny)
    git(worktree, "commit", "-q", "--allow-empty", "-m", "slice")
    assert isinstance(alone("toolu_z", crossing + 200), turns.Deny)
    assert list(heads.parent.glob("hard-*"))


@pytest.fixture()
def committed(tmp_path, worktree, monkeypatch):
    """`committed(alone)` is a scoped agent latched at a commit past its warn mark: its
    `judge(cwd)` judges its next call there, each in a process of its own with `alone`, and
    `reads` lists the folders `HEAD` was read in since the latch."""
    from moxi_usage import stop

    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    crossing, reads, real, count = scope_at("1x"), [], stop.read_head, iter(range(99))

    def make(alone):
        def judge(cwd=worktree, tokens=None):
            if alone:
                ceiling.reset()
            n = next(count)
            return ceiling.judge(scoped_call(a, f"toolu_{n}", tokens or crossing + n, cwd))

        assert isinstance(judge(), turns.Allow)
        git(worktree, "commit", "-q", "--allow-empty", "-m", "slice")
        assert isinstance(judge(), turns.Deny)
        monkeypatch.setattr(stop, "read_head", lambda cwd, *a: reads.append(cwd) or real(cwd, *a))
        return SimpleNamespace(agent=a, judge=judge, reads=reads, root=root)

    return make


@pytest.mark.parametrize("alone", [False, True])
def test_an_agent_latched_at_a_commit_stays_latched_wherever_its_next_call_runs(
        tmp_path, worktree, committed, alone):
    other, bare = tmp_path / "other", tmp_path / "bare"
    other.mkdir()
    bare.mkdir()
    git(other, "init", "-q")
    git(other, "commit", "-q", "--allow-empty", "-m", "elsewhere")
    made = committed(alone)
    for cwd in (worktree, bare, other, None, worktree):
        assert isinstance(made.judge(cwd), turns.Deny), cwd
    git(worktree, "reset", "-q", "--soft", "HEAD^")       # HEAD is the baseline again
    assert isinstance(made.judge(), turns.Deny)
    assert isinstance(made.judge(bare, 6 * scope_at("1x")), turns.Deny)
    assert made.reads == []                               # no git for a latched agent


@pytest.mark.parametrize("alone", [False, True])
def test_an_agent_latched_at_a_commit_stays_latched_while_its_record_cannot_be_read(
        committed, alone):
    made = committed(alone)
    a = made.agent
    os.remove(a.child.path)
    if alone:
        ceiling.reset()
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    assert made.reads == []
    assert ceiling.judge(a.call("Write", {"file_path": str(made.root / "build-report.md"),
                                          "content": "state: left"})) is None


def test_an_agent_latched_at_a_commit_goes_on_under_a_raised_warn_mark(worktree, committed):
    made = committed(alone=True)
    raised = scope_config(at_commit=True).replace('"1.5x"', '"4x"')
    write_config(raised.replace('"1x"', '"3x"'))
    git(worktree, "reset", "-q", "--soft", "HEAD^")
    assert made.judge() is None


def test_an_agent_latched_at_its_hard_mark_goes_on_under_a_raised_one(
        tmp_path, worktree, monkeypatch):
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    past = scope_at("1.5x")
    assert isinstance(ceiling.judge(scoped_call(a, "toolu_x", past, worktree)), turns.Deny)
    write_config(scope_config(at_commit=True).replace('"1.5x"', '"4x"'))
    ceiling.reset()
    assert not isinstance(ceiling.judge(scoped_call(a, "toolu_y", past, worktree)), turns.Deny)


@pytest.mark.parametrize("scope", [True, False])
def test_an_agent_with_no_switched_scope_keeps_no_heads(tmp_path, worktree, scope):
    write_config(scope_config(default=True, at_commit=None if scope else True))
    a = scoped(tmp_path, prompt=None if scope else "look")
    ceiling.judge(scoped_call(a, "toolu_x", 90_000, worktree))
    assert not (ceiling.marker_dir(SESSION, AGENT) / ceiling.HEADS).exists()


def test_a_scopes_heads_are_its_agents_own_and_making_them_sweeps_old_agents(
        tmp_path, worktree):
    old = ceiling.marker_dir(SESSION, "a0190b0000000old")
    old.mkdir(parents=True)
    os.utime(old, (0, 0))
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config(at_commit=True))
    a = scoped(root)
    ceiling.judge(scoped_call(a, "toolu_x", scope_at("1x"), worktree))
    assert (ceiling.marker_dir(SESSION, AGENT) / ceiling.HEADS).is_file()
    assert not old.exists()


def test_an_unmatched_agent_reads_no_head_under_a_switched_scope(tmp_path, monkeypatch):
    from moxi_usage import stop

    write_config(scope_config(default=True, at_commit=True))
    quoted = f"Someone quoted Brief for round x, stage N4, role build; round folder {tmp_path}"
    a = scoped(tmp_path, prompt=quoted)
    monkeypatch.setattr(stop, "read_head", lambda *a: pytest.fail("HEAD was read"))
    assert ceiling.judge(scoped_call(a, "toolu_x", 50_000, str(tmp_path))) is None


@pytest.fixture
def short_place(monkeypatch):
    """A folder with a short path, and Codex's home and usage's state in it, for a test
    that writes a Codex rollout and latches its agent: the rollout's path and that of a
    marker under two session ids, each with its temporary name while it is written, pass
    Windows' 260 characters under pytest's tmp, where the test's own home is."""
    with short_dir("cg-") as base:
        monkeypatch.setenv("CODEX_HOME", str(base / "codex"))
        monkeypatch.setenv("MOXI_USAGE_STATE_HOME", str(base / "state"))
        yield base


def test_a_codex_child_skips_carried_history_and_keeps_the_default_rule(short_place):
    write_config(scope_config(default=True))
    parent = "0190c000-0000-7000-8000-0000000004c3"
    meta = spawn_meta(parent)
    meta["subagent_history_start_ordinal"] = 5
    r = CodexRollout(Path(sessions.root("codex")), thread_id=THREAD, meta_fields=meta)
    r.user(f"Brief for round example, stage N4, role build; round folder {short_place}")
    r.request(token_usage(input_tokens=10_000, cached=0), response_id="parent")
    r.assistant("parent history ends")
    r.event("agent_message", encrypted_content="gAAAA")
    r.request(token_usage(input_tokens=30_000, cached=0), response_id="child-1")
    r.request(token_usage(input_tokens=700_000, cached=0), response_id="child-2")
    r.write()
    call = SimpleNamespace(harness="codex", session_id=parent, agent_id=THREAD,
                           tool="exec_command", input={}, cwd="/work/project",
                           record_path=str(r.path), env={})
    assert isinstance(ceiling.judge(call), turns.Deny)
    agent = ceiling._agent("codex", parent, THREAD)
    assert agent.scope is None and agent.scope_checked
    assert (ceiling.marker_dir(parent, THREAD) / "hard-600000").is_file()


def test_a_nested_codex_child_takes_its_history_start_from_line_one_only(short_place):
    """A child of a child carries its parent's line-1 `session_meta`, with the parent's
    own, smaller history start. Only line 1's start counts, so the brief in the parent's
    own range stays carried history and matches no scope."""
    write_config(scope_config(default=True))
    grandparent = "0190c000-0000-7000-8000-0000000004c2"
    parent = "0190c000-0000-7000-8000-0000000004c3"
    meta = spawn_meta(parent, depth=2)
    meta["subagent_history_start_ordinal"] = 10
    r = CodexRollout(Path(sessions.root("codex")), thread_id=THREAD, meta_fields=meta)
    carried = spawn_meta(grandparent)
    carried["subagent_history_start_ordinal"] = 2
    assert r.line("session_meta", {"session_id": parent, "id": parent, **carried}) == 2
    r.request(token_usage(input_tokens=5_000, cached=0), response_id="grandparent")
    assert r.user("Brief for round example, stage N4, role build; "
                  f"round folder {short_place}") == 5
    r.request(token_usage(input_tokens=10_000, cached=0), response_id="parent")
    r.assistant("parent history")
    r.assistant("parent history ends")
    r.assistant("spawning")
    assert r.event("agent_message", encrypted_content="gAAAA") == 11
    r.request(token_usage(input_tokens=30_000, cached=0), response_id="child-1")
    r.request(token_usage(input_tokens=700_000, cached=0), response_id="child-2")
    r.write()
    call = SimpleNamespace(harness="codex", session_id=parent, agent_id=THREAD,
                           tool="exec_command", input={}, cwd="/work/project",
                           record_path=str(r.path), env={})
    assert isinstance(ceiling.judge(call), turns.Deny)
    agent = ceiling._agent("codex", parent, THREAD)
    assert agent.history_start == 10
    assert agent.prompt is None
    assert agent.scope is None and agent.scope_checked
    assert (ceiling.marker_dir(parent, THREAD) / "hard-600000").is_file()


@pytest.mark.parametrize("row,said", [
    ('name = "build"\nmatch = "["\nwarn_at = "1x"\nstop_at = "1.5x"',
     "invalid match"),
    ('name = "build"\nmatch = "Brief"\nwarn_at = "soon"\nstop_at = "1.5x"',
     "warn_at"),
    ('name = "build"\nmatch = "Brief"\nwarn_at = "1.5x"\nstop_at = "1x"',
     "stop_at"),
    ('name = "build"\nmatch = "Brief"\nwarn_at = "1x"\nstop_at = "1.5x"\nextra = 1',
     "unknown keys"),
    ('name = "build"\nmatch = "Brief"\nwarn_at = "1x"\nstop_at = "1.5x"\n'
     'stop_at_commit = "yes"', "stop_at_commit"),
])
def test_a_bad_scope_is_refused(row, said):
    with pytest.raises(ConfigError, match=said):
        settings.check(f"[[ceiling.scopes]]\n{row}\n")


# --- the bands --------------------------------------------------------------------------

def test_below_the_warning_band_the_call_runs_with_nothing_added():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN - 1)
    assert ceiling.judge(a.call()) is None
    assert not ceiling.state_dir().exists()


def test_the_warning_is_one_added_line_once():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN + 5)
    got = ceiling.judge(a.call(turns_call=True))
    assert isinstance(got, turns.Allow)
    assert "100,005 input tokens" in got.line and "(now 120,005)" in got.line
    assert "hard stop at 150,000 added" in got.line
    a.context(20_000 + WARN + 900)
    assert ceiling.judge(a.call()) is None
    ceiling.reset()                          # the endpoint starts again: the marker holds
    assert ceiling.judge(a.call()) is None


def test_in_the_warning_band_the_marker_is_written_once_per_endpoint(monkeypatch):
    from moxi import files

    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN + 5)
    writes = []
    real = files.update
    monkeypatch.setattr(files, "update", lambda *x, **k: writes.append(x[0]) or real(*x, **k))
    assert isinstance(ceiling.judge(a.call()), turns.Allow)
    for extra in (10, 20, 30):
        a.context(20_000 + WARN + extra)
        assert ceiling.judge(a.call()) is None
    assert len(writes) == 1
    ceiling.reset()                          # a new endpoint reads the marker once
    assert ceiling.judge(a.call()) is None
    assert ceiling.judge(a.call()) is None
    assert len(writes) == 2


def test_past_the_hard_mark_the_call_is_refused_with_the_deny_text():
    write_config(THRESHOLDS + 'deny_text = "Stop: {growth} grown, past {hard}."\n')
    a = started()
    a.context(20_000 + HARD + 1)
    got = ceiling.judge(a.call("Grep"))
    assert isinstance(got, turns.Deny)
    assert got.reason.startswith("Stop: 150,001 grown, past 150,000.")
    assert "Grep is not a wrap-up operation" in got.reason


def test_the_hard_latch_survives_a_compaction_and_a_restart():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    a.child.compaction()
    a.context(30_000)                        # the context shrank: growth is small again
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    ceiling.reset()
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    marker = ceiling.marker_dir(SESSION, AGENT) / f"hard-{HARD}"
    assert json.loads(marker.read_text())["growth"] == HARD


def test_a_new_hard_threshold_is_its_own_latch():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    write_config("[ceiling]\nwarn_tokens = 100000\nhard_tokens = 900000\n")
    a.context(20_000 + HARD + 10)
    assert isinstance(ceiling.judge(a.call()), turns.Allow)      # warned, not latched


def test_return_tools_run_before_any_measurement_even_when_latched(monkeypatch):
    write_config(THRESHOLDS + 'return_tools = ["StructuredOutput", "Finish"]\n')
    a = started()
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    monkeypatch.setattr(ceiling, "_measure", lambda *a: pytest.fail("measured"))
    monkeypatch.setattr(ceiling, "read_hard", lambda *a: pytest.fail("read the latch"))
    assert ceiling.judge(a.call("StructuredOutput")) is None
    assert ceiling.judge(a.call("Finish")) is None


def test_the_main_loops_calls_are_never_judged():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    call = a.call()
    call.agent_id = None
    assert ceiling.judge(call) is None


def test_past_the_ceiling_the_allowlist_lets_the_hand_off_through(tmp_path):
    notes, work = tmp_path / "notes", tmp_path / "work"
    repo = work / "build"
    for d in (notes, repo):
        d.mkdir(parents=True)
    write_config(THRESHOLDS + f'handoff_roots = [{toml_string(notes)}]\n'
                 f'work_roots = [{toml_string(work)}]\n'
                 'allow_commands = [["make", "handoff"]]\n')
    a = started()
    a.context(20_000 + HARD)
    cwd = str(tmp_path)
    assert ceiling.judge(a.call("Write", {"file_path": str(notes / "r.md")}, cwd=cwd)) is None
    assert ceiling.judge(a.call("Bash", {"command": f"git -C {repo.as_posix()} status --short"},
                                cwd=cwd)) is None
    assert ceiling.judge(a.call("Bash", {"command": f"cd {repo.as_posix()} && make handoff"},
                                cwd=cwd)) is None
    got = ceiling.judge(a.call("Bash", {"command": f"git -C {repo.as_posix()} push"}, cwd=cwd))
    assert isinstance(got, turns.Deny) and "wrap-up git takes status, diff" in got.reason
    got = ceiling.judge(a.call("Write", {"file_path": str(tmp_path / "r.md")}, cwd=cwd))
    assert isinstance(got, turns.Deny)


def test_the_baseline_is_the_agents_first_request_read_once(monkeypatch):
    write_config(THRESHOLDS)
    a = started(50_000)
    a.context(60_000)
    reads = []
    real = ceiling._first
    monkeypatch.setattr(ceiling, "_first", lambda s, src: reads.append(1) or real(s, src))
    assert ceiling.judge(a.call()) is None
    a.context(50_000 + WARN)
    assert isinstance(ceiling.judge(a.call()), turns.Allow)
    assert reads == [1]


def test_a_codex_agents_own_rollout_is_its_source():
    write_config(THRESHOLDS)
    r = CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    r.turn()
    r.user("go")
    r.request(token_usage(input_tokens=30_000, cached=0), response_id="resp_1")
    r.request(token_usage(input_tokens=30_000 + HARD, cached=0), response_id="resp_2")
    r.turn_end()
    r.write()
    call = SimpleNamespace(harness="codex", session_id="0190c000-parent", agent_id=THREAD,
                           tool="exec_command", input={}, cwd="/work/project",
                           record_path=str(r.path), env={})
    assert isinstance(ceiling.judge(call), turns.Deny)


def test_a_latched_codex_agent_can_still_write_its_hand_off_and_commit(short_place):
    """Codex's hooks name its shell tool `Bash` with the shell text in `command`, and its
    file tool `apply_patch` with the patch text in `command`."""
    notes, work = short_place / "notes", short_place / "work"
    repo = work / "build"
    for d in (notes, repo):
        d.mkdir(parents=True)
    write_config(THRESHOLDS + f'handoff_roots = [{toml_string(notes)}]\n'
                 f'work_roots = [{toml_string(work)}]\n')
    r = CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    r.turn()
    r.user("look into it")
    r.request(token_usage(input_tokens=30_000, cached=0), response_id="resp_1")
    r.request(token_usage(input_tokens=30_000 + HARD, cached=0), response_id="resp_2")
    r.write()
    parent = "0190c000-0000-7000-8000-0000000004c3"

    def call(tool, tool_input):
        return turns.ToolCall("codex", parent, THREAD, tool, "exec-1", tool_input,
                              str(short_place), str(r.path), {}, ())

    def patch(*lines):
        return "\n".join(("*** Begin Patch", *lines, "*** End Patch")) + "\n"

    report = notes / "hand-off.md"
    got = ceiling.judge(call("Bash", {"command": "ls"}))
    assert isinstance(got, turns.Deny) and "ls is not a wrap-up command" in got.reason
    assert ceiling.latched()[0].agent_id == THREAD
    assert ceiling.judge(call("apply_patch", {"command": patch(
        f"*** Add File: {report}", "+# Hand-off", "+", "+done: the parser")})) is None
    assert ceiling.judge(call("apply_patch", {"command": patch(
        "*** Update File: notes/hand-off.md", "@@", "-done: the parser",
        "+done: the parser and its tests")})) is None
    assert ceiling.judge(call("Bash", {"command": f"cd {repo.as_posix()} && git add -A"})) is None
    assert ceiling.judge(call("Bash", {"command": f"git -C {repo.as_posix()} commit -m 'hand off'"})) is None
    for tool, tool_input, why in [
        ("apply_patch", {"command": patch(f"*** Add File: {repo}/x.py", "+x")}, "must end in .md"),
        ("apply_patch", {"command": patch(f"*** Delete File: {report}")}, "deletes a file"),
        ("apply_patch", {"command": patch(f"*** Update File: {report}",
                                          f"*** Move to: {notes}/moved.md", "@@", "+x")},
         "moves a file"),
        ("apply_patch", {"input": patch(f"*** Add File: {report}", "+x")}, "no patch text"),
        ("Bash", {"command": f"git -C {repo.as_posix()} push"}, "wrap-up git takes status, diff"),
    ]:
        got = ceiling.judge(call(tool, tool_input))
        assert isinstance(got, turns.Deny) and why in got.reason, (tool_input, got)


@pytest.mark.parametrize("scoped_rule", [False, True])
def test_a_latched_agent_takes_path_add_and_a_new_commit_but_refuses_amend(
        tmp_path, scoped_rule):
    from moxi_usage.allowlist import allowed

    repo = tmp_path / "work"
    repo.mkdir()
    if scoped_rule:
        root = tmp_path / "round"
        root.mkdir()
        write_config(scope_config())
        a = scoped(root)
        a.child.compaction(pre_tokens=scope_at("1x"))
        a.t.write()
    else:
        write_config(THRESHOLDS)
        a = started()
        a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call(cwd=str(repo))), turns.Deny)
    for command in ("git add tracked.py nested/new.py",
                    "git commit -am 'finish the slice'"):
        assert ceiling.judge(a.call("Bash", {"command": command}, cwd=str(repo))) is None
    command = "git commit --amend --no-edit"
    got = ceiling.judge(a.call("Bash", {"command": command}, cwd=str(repo)))
    ok, reason = allowed("Bash", {"command": command}, str(repo))
    assert not ok
    assert isinstance(got, turns.Deny) and got.reason.endswith(f"({reason})")


# --- markers ----------------------------------------------------------------------------

def test_markers_live_in_a_private_dir_per_agent():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN)
    ceiling.judge(a.call())
    where = ceiling.marker_dir(SESSION, AGENT)
    assert where == Layout("usage").state_dir() / "ceiling" / SESSION / AGENT
    assert (where / f"warn-{WARN}").is_file()
    if os.name == "posix":  # Windows keeps no mode bits
        assert os.stat(where).st_mode & 0o777 == 0o700
        assert os.stat(where.parent).st_mode & 0o777 == 0o700


def test_making_an_agents_dir_sweeps_old_ones():
    write_config(THRESHOLDS)
    old = ceiling.state_dir() / "old-session" / "old-agent"
    old.mkdir(parents=True)
    (old / "warn-1").write_text("{}")
    stale = NOW - 8 * 86400
    for p in (old / "warn-1", old):
        os.utime(p, (stale, stale))
    kept = ceiling.state_dir() / "new-session" / "new-agent"
    kept.mkdir(parents=True)
    a = started()
    a.context(20_000 + WARN)
    assert isinstance(ceiling.decide(a.call(), now=NOW), turns.Allow)
    assert not old.exists() and not old.parent.exists()
    assert kept.exists()


def test_an_id_that_cannot_name_a_dir_still_warns_once_and_latches_in_memory():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN)
    call = a.call()
    for bad in ("../x", ".hidden", "a/b"):
        assert ceiling.marker_dir(SESSION, bad) is None
    assert ceiling.marker_dir("s/../x", AGENT) is None
    ceiling._agent("claude", SESSION, AGENT)            # held as for any agent
    monkey = ceiling.marker_dir
    try:
        ceiling.marker_dir = lambda *a, **k: None
        assert isinstance(ceiling.judge(call), turns.Allow)
        assert ceiling.judge(call) is None
        a.context(20_000 + HARD)
        assert isinstance(ceiling.judge(call), turns.Deny)
        a.context(25_000)
        assert isinstance(ceiling.judge(call), turns.Deny)
    finally:
        ceiling.marker_dir = monkey
    assert not ceiling.state_dir().exists()


def test_the_marks_verb_lists_the_agents_past_the_ceiling(capsys):
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    ceiling.decide(a.call(), now=NOW)
    (found,) = ceiling.latched()
    assert (found.session_id, found.agent_id, found.growth, found.threshold, found.at) == (
        SESSION, AGENT, HARD, HARD, NOW)
    assert cli.main(["marks"]) == 0
    assert f"{SESSION} agent {AGENT}: past the worker ceiling" in capsys.readouterr().out
    assert cli.main(["marks", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ceiling"][0]["growth"] == HARD


def test_the_doctor_sweep_uses_the_ceilings_own():
    write_config(THRESHOLDS)
    old = ceiling.state_dir() / "s1" / "a1"
    old.mkdir(parents=True)
    stale = NOW - 8 * 86400
    os.utime(old, (stale, stale))
    row = doctor.marks_row(now=NOW)
    assert row.state == "ok" and "the ceiling markers of 1 agent" in row.detail
    assert not old.parent.exists()


# --- config and failing open ------------------------------------------------------------

@pytest.mark.parametrize("text, key", [
    ('[ceiling]\nhandoff_roots = ["notes"]\n', "ceiling.handoff_roots"),
    ('[ceiling]\nwork_roots = ["/ok", "rel/dir"]\n', "ceiling.work_roots"),
    ('[ceiling]\nallow_commands = ["make handoff"]\n', "ceiling.allow_commands"),
    ('[ceiling]\nallow_commands = [[]]\n', "ceiling.allow_commands"),
    ('[ceiling]\nallow_commands = [["make", ""]]\n', "ceiling.allow_commands"),
])
def test_the_config_check_refuses_a_relative_root_or_a_bad_command(text, key):
    with pytest.raises(ConfigError) as caught:
        settings.check(text)
    assert key in str(caught.value)


def test_the_config_check_takes_roots_from_home_and_word_lists():
    settings.check('[ceiling]\nhandoff_roots = ["~/notes"]\nwork_roots = ["/tmp/w"]\n'
                   'allow_commands = [["make", "handoff"]]\n')
    write_config('[ceiling]\nhandoff_roots = ["~/notes"]\n')
    assert ceiling.rules().handoff_roots == (os.path.normpath(os.path.expanduser("~/notes")),)


def test_a_config_that_cannot_be_read_makes_the_judge_raise(caplog):
    write_config(THRESHOLDS + "enabled = \"maybe\"\n")
    a = started()
    a.context(20_000 + HARD)
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        with pytest.raises(ceiling.Unchecked, match="usage's config can't be read"):
            ceiling.judge(a.call())
    assert "the worker ceiling can't check a subagent's calls" in caplog.text


def test_every_error_makes_the_judge_raise(monkeypatch, caplog):
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    monkeypatch.setattr(ceiling, "_measure", lambda *a: 1 / 0)
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        with pytest.raises(ZeroDivisionError):
            ceiling.judge(a.call())
    assert "could not check a call" in caplog.text


def test_an_agent_with_no_request_yet_is_allowed():
    write_config(THRESHOLDS)
    a = Agent()
    a.t.write()
    assert ceiling.judge(a.call()) is None
    assert ceiling.judge(a.call(agent_id="a-not-listed")) is None


def test_the_texts_fill_their_counts_and_survive_stray_braces():
    assert ceiling.fill("{growth}/{current}/{hard}", growth=1200, current=None,
                        hard=300000) == "1,200/unknown/300,000"
    assert ceiling.fill("a {b} {", growth=1, current=2, hard=3) == "a {b} {"


def test_the_default_texts_carry_the_wrap_up_recipe_and_ask_for_the_hand_off_block():
    # The warning says to finish the smallest unit and return; the refusal gives the
    # commit recipe the lexer lets through, where the commit line comes from, and the
    # CEILING HANDOFF block to return.
    current = settings.current()
    warning = ceiling.fill(current["ceiling.warning_text"], growth=250_100, current=310_000,
                           hard=300_000)
    assert "added 250,100 input tokens" in warning and "(now 310,000)" in warning
    assert "hard stop at 300,000" in warning
    assert "Finish the smallest safe unit, commit it" in warning
    assert "done, left, and where, then return to the parent" in warning
    deny = ceiling.fill(current["ceiling.deny_text"], growth=300_100, current=None,
                        hard=300_000)
    assert "added 300,100 input tokens, hard stop 300,000" in deny
    assert "`git -C <dir> ...` or `cd <dir> && git ...`" in deny
    assert "one -m in single quotes" in deny and "no heredoc, $ or backtick" in deny
    assert "`cd <dir> && moxi repo rules`" in deny
    assert "every trailer in the last paragraph of the one -m" in deny
    assert "Return CEILING HANDOFF with done, commit or uncommitted state, report path, " \
        "left, and the next first action" in deny
    # The commit-line command the refusal names is one a latched agent may run, whole.
    assert current["ceiling.allow_commands"] == [["moxi", "repo", "rules"]]
    assert current["ceiling.handoff_roots"] == [] and current["ceiling.work_roots"] == []


def test_a_latched_agent_may_get_its_commit_line_with_no_config(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    cwd = str(tmp_path)
    assert ceiling.judge(a.call("Bash", {"command": f"cd {repo.as_posix()} && moxi repo rules"},
                                cwd=cwd)) is None
    got = ceiling.judge(a.call("Bash", {"command": f"cd {repo.as_posix()} && moxi repo rules x"},
                               cwd=cwd))
    assert isinstance(got, turns.Deny) and "CEILING HANDOFF" in got.reason


def test_importing_the_judge_costs_next_to_nothing():
    import subprocess
    import sys

    code = ("import sys, __future__; before = set(sys.modules); import moxi_usage.ceiling; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert sorted(out) == ["moxi_usage", "moxi_usage.ceiling"]


def bare_read(path: Path) -> None:
    """The yardstick: the agent's record read whole, each line decoded."""
    with open(path, "rb") as fh:
        for line in fh:
            json.loads(line)


@pytest.mark.timed
def test_the_judge_below_the_warning_band_costs_under_twenty_bare_reads(timed_reading):
    """A judge below the band costs under 20 bare reads of the agent's record (about 9 on
    Linux, 6 on Windows), so a slow machine moves both sides of the bound."""
    write_config(THRESHOLDS)
    a = started()
    a.context(30_000)
    call = a.call()
    assert ceiling.judge(call) is None
    record = a.child.path
    judged, bare = [], []
    for _ in range(7):                       # interleaved, so a busy machine slows both
        t0 = time.perf_counter()
        for _ in range(10):
            bare_read(record)
        bare.append(time.perf_counter() - t0)
        t0 = time.perf_counter()
        for _ in range(10):
            assert ceiling.judge(call) is None
        judged.append(time.perf_counter() - t0)
    judge_ms, bare_ms = statistics.median(judged) * 100, statistics.median(bare) * 100
    timed_reading(judge_ms / bare_ms, 20, "x")
    assert judge_ms < 20 * bare_ms, f"judge {judge_ms:.3f} ms, bare read {bare_ms:.3f} ms"


def test_an_opencode_child_session_past_the_ceiling_hands_off_by_opencodes_tools(tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    write_config(THRESHOLDS + f'handoff_roots = [{toml_string(notes)}]\n')
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    main = db.session(model=("anthropic", MODEL))
    kid = main.child(title="look")

    def context(tokens):
        kid.user("look", model=("anthropic", MODEL))
        reply = kid.assistant(model=("anthropic", MODEL))
        reply.step(input_tokens=tokens - 10, cache_read=10, output=10)
        reply.complete()
        db.write()

    def call(tool, tool_input):
        return SimpleNamespace(harness="opencode", session_id=kid.id, agent_id=kid.id,
                               tool=tool, tool_use_id="call_1", input=tool_input,
                               cwd=str(tmp_path), record_path=None, env={}, prompts=())

    context(20_000)
    context(20_000 + HARD)
    for field in ("filePath", "path"):
        assert ceiling.judge(call("write", {field: str(notes / "r.md"), "content": "x"})) \
            is None
    assert ceiling.judge(call("bash", {"command": "git status --short"})) is None
    got = ceiling.judge(call("bash", {"command": "pytest -q"}))
    assert isinstance(got, turns.Deny) and "pytest is not a wrap-up command" in got.reason
    got = ceiling.judge(call("write", {"filePath": str(tmp_path / "r.md"), "content": "x"}))
    assert isinstance(got, turns.Deny)


# --- what raises ------------------------------------------------------------------------
# A judge that can't check a call raises; None means it looked. Each fault is raised
# through `judge`, on the plain path (token thresholds) and the scoped one.

def test_the_guard_declares_its_bound_for_a_new_process_reading_the_record():
    from moxi_usage.guards import GUARDS

    assert GUARDS[0].deadline_ms == 2000
    assert GUARDS[1].deadline_ms == turns.Guard("x", {}).deadline_ms


def unlisted(state, reason="the subagents folder cannot be listed: denied", *, parts=()):
    """sessions' `subagents` answering `state` for every session."""
    real = sessions.subagents

    def listing(source):
        found = real(source)
        if state == "listed":
            return type(found)(found.source, "listed", entries=found.entries,
                               unreadable_parts=parts)
        return type(found)(found.source, state, reason)
    return listing


def scoped_agent(tmp_path, *, model=MODEL, row=""):
    """A scoped agent at four calls, below both its marks."""
    root = tmp_path / "round"
    root.mkdir(exist_ok=True)
    write_config(scope_config() + row)
    return scoped(root, model=model)


@pytest.mark.parametrize("scope", [False, True])
def test_a_session_whose_record_is_not_found_makes_the_judge_raise(tmp_path, scope):
    write_config(scope_config() if scope else THRESHOLDS)
    call = SimpleNamespace(harness="claude", session_id=SESSION, agent_id=AGENT, tool="Grep",
                           tool_use_id="toolu_1", input={}, cwd="/work", record_path=None,
                           env={}, prompts=())
    with pytest.raises(ceiling.Unchecked, match=f"no session {SESSION} found"):
        ceiling.judge(call)


@pytest.mark.parametrize("scope", [False, True])
@pytest.mark.parametrize("state", ["unreadable", "unsupported"])
def test_a_listing_of_subagents_that_cannot_be_read_makes_the_judge_raise(
        tmp_path, monkeypatch, scope, state):
    write_config(scope_config() if scope else THRESHOLDS)
    a = Agent()
    a.t.write()
    monkeypatch.setattr(sessions, "subagents", unlisted(state))
    with pytest.raises(ceiling.Unchecked, match=f"{state}: the subagents folder"):
        ceiling.judge(a.call())


@pytest.mark.parametrize("scope", [False, True])
def test_a_listing_with_a_part_that_cannot_be_read_makes_the_judge_raise(
        tmp_path, monkeypatch, scope):
    write_config(scope_config() if scope else THRESHOLDS)
    a = Agent()
    a.t.write()
    monkeypatch.setattr(sessions, "subagents",
                        unlisted("listed", parts=(("workflows/w1", "denied"),)))
    with pytest.raises(ceiling.Unchecked, match="workflows/w1 can't be read: denied"):
        ceiling.judge(a.call(agent_id="a-not-listed"))


@pytest.mark.parametrize("scope", [False, True])
def test_an_agent_read_before_that_is_no_longer_listed_makes_the_judge_raise(
        tmp_path, scope):
    if scope:
        a = scoped_agent(tmp_path)
    else:
        write_config(THRESHOLDS)
        a = started()
        assert ceiling.judge(a.call()) is None
    ceiling.reset()                              # a new process: the marker dir says it
    ceiling.marker_dir(SESSION, AGENT).mkdir(parents=True)
    os.remove(a.child.path)
    with pytest.raises(ceiling.Unchecked, match="read before, is no longer among"):
        ceiling.judge(a.call())


@pytest.mark.parametrize("scope", [False, True])
def test_an_agent_record_that_cannot_be_read_makes_the_judge_raise(tmp_path, monkeypatch,
                                                                     scope):
    a = scoped_agent(tmp_path) if scope else started()
    if not scope:
        write_config(THRESHOLDS)
    ceiling.reset()

    def unreadable(*args, **kwargs):
        raise sessions.Unreadable("the file is locked")

    monkeypatch.setattr(sessions, "records_since" if scope else "last_context", unreadable)
    with pytest.raises(sessions.Unreadable, match="locked"):
        ceiling.judge(a.call())


def test_a_newest_request_further_back_than_a_read_goes_makes_the_judge_raise(monkeypatch):
    write_config(THRESHOLDS)
    a = started()
    monkeypatch.setattr(sessions, "last_context", lambda source, **kw: sessions.ContextSize(
        tokens=None, time=None, holds_output=False, ended="limit"))
    with pytest.raises(ceiling.Unchecked, match="further back than a read goes"):
        ceiling.judge(a.call())


def test_a_codex_agent_whose_rollout_is_gone_makes_the_judge_raise(tmp_path):
    write_config(THRESHOLDS)
    call = SimpleNamespace(harness="codex", session_id="0190c000-parent", agent_id=THREAD,
                           tool="exec_command", input={}, cwd="/work/project",
                           record_path=str(tmp_path / "gone.jsonl"), env={})
    with pytest.raises(sessions.Unreadable):
        ceiling.judge(call)


def no_reads(tokens):
    made = usage(input_tokens=tokens - 10, cache_read=10, cache_write=0)
    del made["cache_read_input_tokens"]
    return made


def test_a_scope_whose_model_has_no_price_and_no_estimate_makes_the_judge_raise(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = Agent(first_prompt=f"Brief for round example, stage N4, role build; round folder "
                           f"{root}", model=NOBODY)
    for _ in range(4):
        a.child.user(a.first_prompt or "look")
        a.first_prompt = None
        a.child.assistant("found", usage=no_reads(40_000), model=NOBODY)
    a.t.write()
    with pytest.raises(ceiling.Unchecked, match="does not say its input tokens"):
        ceiling.judge(a.call())


ZERO_ROW = f'''
[[model]]
id = "{NOBODY}"
input = 0.0
output = 1.0
cache_read = 0.0
'''


def test_a_scope_on_a_price_row_that_gives_no_mark_makes_the_judge_raise(tmp_path):
    with pytest.raises(ceiling.Unchecked, match="can't be worked out"):
        scoped_agent(tmp_path, model=NOBODY, row=ZERO_ROW)


def test_a_scope_on_a_price_row_that_does_not_read_makes_the_judge_raise(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    Layout("usage").config_file().write_text(
        scope_config() + f'\n[[model]]\nid = "{MODEL}"\ninput = "dear"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match=f"row 1 \\({MODEL}\\) has input 'dear'"):
        ceiling.judge(a.call())


def test_a_scope_on_an_estimate_does_not_raise(tmp_path, monkeypatch):
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    scoped_agent(tmp_path, model=NOBODY)          # judged None at four calls, below its marks


def test_a_hard_marker_that_cannot_be_read_makes_the_judge_raise_unless_the_record_refuses():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + WARN)
    assert isinstance(ceiling.judge(a.call()), turns.Allow)
    marker = ceiling.marker_dir(SESSION, AGENT) / f"hard-{HARD}"
    marker.write_text("not json")
    ceiling.reset()
    with pytest.raises(ceiling.Unchecked, match=f"hard-{HARD} can't be read"):
        ceiling.judge(a.call())
    a.context(20_000 + HARD)                     # the record shows the refusal itself
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


def test_a_scope_hard_marker_that_cannot_be_read_makes_the_judge_raise(tmp_path):
    a = scoped_agent(tmp_path)
    agent = ceiling._agent("claude", SESSION, AGENT)
    hard = thresholds.point(agent.fold, marks=("1.5x",)).marks["1.5x"].tokens
    where = ceiling.marker_dir(SESSION, AGENT)
    where.mkdir(parents=True)
    (where / f"hard-{hard}").write_text("[1, 2]")
    with pytest.raises(ceiling.Unchecked, match="holds no JSON object"):
        ceiling.judge(a.call())


@pytest.mark.parametrize("past", [WARN, HARD])
def test_a_marker_that_cannot_be_written_leaves_the_verdict_as_it_is(monkeypatch, past):
    from moxi import files

    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + past)

    def refused(*args, **kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(files, "update", refused)
    got = ceiling.judge(a.call())
    assert isinstance(got, turns.Deny if past == HARD else turns.Allow)
    a.context(25_000)
    again = ceiling.judge(a.call())
    assert isinstance(again, turns.Deny) if past == HARD else again is None


# --- what stays None ---------------------------------------------------------------------

def test_a_new_agent_whose_record_is_not_written_yet_is_allowed_on_claude(monkeypatch):
    write_config(THRESHOLDS)
    a = Agent()
    a.t.write()                                  # no subagents folder yet
    assert ceiling.judge(a.call(agent_id="a-new-one")) is None
    other = a.t.subagent("a-other")              # a folder holding another agent only
    other.user("look")
    a.t.write()
    assert ceiling.judge(a.call(agent_id="a-new-one")) is None
    assert not ceiling.state_dir().exists()


def test_a_codex_agent_with_no_request_yet_is_allowed():
    write_config(THRESHOLDS)
    r = CodexRollout(Path(sessions.root("codex")), thread_id=THREAD)
    r.turn()
    r.user("go")
    r.write()
    call = SimpleNamespace(harness="codex", session_id="0190c000-parent", agent_id=THREAD,
                           tool="exec_command", input={}, cwd="/work/project",
                           record_path=str(r.path), env={})
    assert ceiling.judge(call) is None


def test_an_opencode_child_with_no_finished_step_yet_is_allowed():
    write_config(THRESHOLDS)
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    main = db.session(model=("anthropic", MODEL))
    kid = main.child(title="look")
    kid.user("look", model=("anthropic", MODEL))
    db.write()
    call = SimpleNamespace(harness="opencode", session_id=kid.id, agent_id=kid.id,
                           tool="bash", tool_use_id="call_1", input={"command": "ls"},
                           cwd="/work", record_path=None, env={}, prompts=())
    assert ceiling.judge(call) is None


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_the_rule_off_a_return_tool_and_the_main_loop_stay_none_on_each_harness(harness):
    write_config("[ceiling]\nenabled = true\n")
    call = SimpleNamespace(harness=harness, session_id=SESSION, agent_id=AGENT, tool="Grep",
                           tool_use_id="t", input={}, cwd="/work", record_path=None, env={},
                           prompts=())
    assert ceiling.judge(call) is None           # off: no thresholds, no record read
    write_config(THRESHOLDS)
    assert ceiling.judge(SimpleNamespace(**{**vars(call), "tool": "StructuredOutput"})) is None
    assert ceiling.judge(SimpleNamespace(**{**vars(call), "agent_id": None})) is None


def test_a_scoped_agent_with_no_request_yet_is_allowed(tmp_path):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = Agent(first_prompt=f"Brief for round example, stage N4, role build; round folder "
                           f"{root}")
    a.t.write()
    assert ceiling.judge(a.call()) is None
    assert ceiling.judge(a.call(agent_id="a-new-one")) is None


# --- a refusal already earned stands --------------------------------------------------------

def test_a_latched_agent_stays_refused_with_its_record_gone():
    write_config(THRESHOLDS)
    a = started()
    a.context(20_000 + HARD)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    os.remove(a.child.path)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)      # held in memory
    ceiling.reset()                                             # read from its marker
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    os.remove(a.t.path)
    ceiling.reset()
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


def test_a_latched_scoped_agent_stays_refused_while_its_record_cannot_be_read(
        tmp_path, monkeypatch):
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = scoped(root)
    a.context(scope_at("1.5x"))
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    os.remove(a.child.path)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


@pytest.mark.parametrize("new_process", [False, True])
def test_an_agent_the_plain_rule_latched_stays_refused_with_scopes_set_and_its_record_gone(
        new_process):
    write_config(scope_config(default=True))
    a = started()
    a.context(20_000 + 600_000)
    assert isinstance(ceiling.judge(a.call()), turns.Deny)
    os.remove(a.child.path)
    if new_process:
        ceiling.reset()
    assert isinstance(ceiling.judge(a.call()), turns.Deny)


def test_an_agent_no_rule_latched_still_raises_with_scopes_set_and_its_record_gone():
    write_config(scope_config(default=True))
    a = started()
    a.context(20_000)
    assert ceiling.judge(a.call()) is None
    os.remove(a.child.path)
    with pytest.raises(Exception, match="cannot be read"):
        ceiling.judge(a.call())


# --- through turns' runner, as the user's machine has it -------------------------------------

def _through_runner(made, caplog):
    """`made` asked of usage.ceiling through turns' own runner, with turns' log caught."""
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("claude", settings=lambda: ([], 3000),
                             record=lambda *a: None, clear=lambda *a: None)
    try:
        runner.reload()
        with caplog.at_level(logging.WARNING, logger="moxi.turns.guards"):
            return runner.ask(made, ["usage.ceiling"])
    finally:
        runner.close()


def test_through_turns_runner_a_raising_judge_lets_the_call_run_with_no_line(monkeypatch,
                                                                             caplog):
    write_config(THRESHOLDS + "enabled = true\n")
    a = started()
    monkeypatch.setattr(ceiling, "decide", lambda call, **kw: 1 / 0)
    got = _through_runner(a.call(turns_call=True), caplog)
    assert got.deny is None and got.lines == () and got.broken == ()
    assert [(b.id, b.log_only) for b in got.breaks] == [("usage.ceiling", True)]
    assert "usage.ceiling could not check a Grep call (it raised ZeroDivisionError" \
        in caplog.text


def test_through_turns_runner_a_scope_on_a_model_with_no_price_gives_no_line(tmp_path,
                                                                             caplog):
    root = tmp_path / "round"
    root.mkdir()
    write_config(scope_config())
    a = Agent(first_prompt=f"Brief for round example, stage N4, role build; round folder "
                           f"{root}", model=NOBODY)
    for _ in range(4):
        a.child.user(a.first_prompt or "look")
        a.first_prompt = None
        a.child.assistant("found", usage=no_reads(40_000), model=NOBODY)
    a.t.write()
    got = _through_runner(a.call(turns_call=True), caplog)
    assert got.deny is None and got.lines == () and got.broken == ()
    assert "usage.ceiling could not check a Grep call" in caplog.text
    assert "does not say its input tokens" in caplog.text
