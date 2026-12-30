"""usage's guards name every setting they read (`guards.SETTING_KEYS`), and its file of
guards loads with the lowest turns usage admits, whose loader knows no `SETTING_KEYS`.

The ceiling's and the stop's samples run a real record through each kind of threshold:
tokens of growth, a scope's multiples on the shipped prices, and a scope (or a stop mark)
on a price row of the user's."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from moxi_dev.setting_keys import Sample, check_setting_keys

from moxi import modules
from moxi.paths import Layout
from moxi_sessions import api as sessions
from moxi_usage import ceiling, guards, models, stop

turns = modules.load("turns").api

SESSION = "0190b000-0000-7000-8000-0000000005a1"
AGENT = "a0190b00000005a1"
MODEL = "claude-opus-5-5"
#: A model the shipped table doesn't know, priced by a row of the user's.
MINE = "claude-mine-1"
MINE_ROW = f'''
[[model]]
id = "{MINE}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 100000
'''
#: A model the table doesn't know and no row prices.
NOBODY = "claude-nobody-9"
WARN, HARD = 100_000, 150_000
TOKENS = f"[ceiling]\nenabled = true\nwarn_tokens = {WARN}\nhard_tokens = {HARD}\n"
SCOPE = '''[ceiling]
enabled = true
[[ceiling.scopes]]
name = "build"
match = "Brief for a build"
warn_at = "1x"
stop_at = "1.5x"
'''
BRIEF = "Brief for a build: the parser"

#: The fields of `Guard` in moxi-turns 0.2.11, the first turns on PyPI, older than the
#: lowest usage admits, and the most a judge's bound may be there (its
#: `guards.max_wait_ms` by default).
FLOOR_FIELDS = ("name", "calls", "who", "match", "match_flags", "judge", "deny", "wants",
                "on_error", "deadline_ms", "switch", "sessions", "doc", "step")
FLOOR_MAX_WAIT_MS = 3000


def config(text: str) -> None:
    path = Layout("usage").config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fresh() -> None:
    """A new process's memory: no agent, latch or cached setting or table."""
    ceiling.reset()
    stop.reset()
    models._cached = None


def block(tokens: int, *, reads: bool = True) -> dict:
    made = sessions.testing.usage(input_tokens=tokens - 10, cache_read=10, cache_write=0)
    if not reads:
        del made["cache_read_input_tokens"]
    return made


class Worker:
    """A Claude session with one subagent, written request by request."""

    def __init__(self, prompt: str = "look", model: str = MODEL, *, reads: bool = True):
        self.model, self.reads, self.prompt = model, reads, prompt
        self.t = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
        self.t.user("go")
        self.t.assistant("ok", usage=block(10_000), model=MODEL)
        self.child = self.t.subagent(AGENT)

    def add(self, *contexts: int) -> Worker:
        for tokens in contexts:
            self.child.user(self.prompt)
            self.prompt = "more"
            self.child.assistant("found", usage=block(tokens, reads=self.reads),
                                 model=self.model)
        self.t.write()
        return self

    def call(self, tool: str = "Grep", tool_input: dict | None = None):
        return turns.ToolCall("claude", SESSION, AGENT, tool, "toolu_1", tool_input or {},
                              "/work/project", str(self.t.path), {})


def tokens(*contexts: int, tool: str = "Grep", tool_input: dict | None = None):
    def make(env):
        fresh()
        config(TOKENS)
        return Worker().add(*contexts).call(tool, tool_input)
    return make


def scoped(mark: str | None, *, model: str = MODEL, row: str = "", below: bool = False):
    """A scoped agent past `mark` (`1x` or `1.5x`), or just below it with `below`, or
    with no mark at all at four calls (`mark` None)."""
    def make(env):
        fresh()
        config(SCOPE + row)
        w = Worker(BRIEF, model).add(40_000, 40_000, 40_000, 40_000)
        if mark is not None:
            at = mark_at(w, mark)
            w.add(at - 1 if below else at)
        fresh()
        return w.call()
    return make


def mark_at(w: Worker, mark: str) -> int:
    """The least context of the agent's next request at or past its scope's `mark`, as
    the ceiling reads the record."""
    from moxi_usage import mark as usage_mark
    from moxi_usage import thresholds

    assert ceiling.decide(w.call()) is None
    agent = ceiling._agent("claude", SESSION, AGENT)

    def limit(state):
        point = thresholds.point(state, marks=("1x", "1.5x"))
        usage_mark.bound_thresholds(point, hard_mark="1.5x", reported_window=None)
        return point.marks[mark].tokens

    candidate = limit(agent.fold)
    for _ in range(20):
        future = agent.fold.copy()
        future.add(thresholds.Call(candidate, cache_read=10, write_5m=0, write_1h=0,
                                   model=w.model))
        if candidate >= limit(future):
            return candidate
        candidate = limit(future)
    raise AssertionError("the scope's mark did not settle")


def unpriced(env):
    fresh()
    config(SCOPE)
    return Worker(BRIEF, NOBODY, reads=False).add(40_000, 40_000, 40_000, 40_000).call()


def unread(env):
    fresh()
    config(TOKENS + 'enabled = "maybe"\n')
    return Worker().add(20_000, 20_000 + HARD).call()


def stamped(request_at: int | None = None, *, tool: str = "Grep",
            tool_input: dict | None = None, text: str = "", model: str = MINE,
            reads: bool = True):
    """A main-loop call of a session stamped to stop at 1.5x, its record on `model`, past
    its stop mark when `request_at` is."""
    def make(env):
        fresh()
        config((MINE_ROW if model == MINE else "") + text)
        t = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                              session_id=SESSION)
        for _ in range(4):
            t.user("go")
            t.assistant("ok", usage=block(20_000, reads=reads), model=model)
        if request_at is not None:
            t.user("go")
            t.assistant("ok", usage=block(request_at, reads=reads), model=model)
        t.write()
        stamps = {"MOXI_USAGE_STOP_AT": "1.5x", "HOME": env["HOME"]}
        return turns.ToolCall("claude", SESSION, None, tool, "toolu_1", tool_input or {},
                              "/work/project", str(t.path), stamps)
    return make


def test_each_guard_names_the_settings_it_reads(monkeypatch):
    from moxi_usage import thresholds

    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)   # g holds still
    check_setting_keys("usage", guards, {
        "ceiling": [
            Sample("pass", tokens(20_000, 20_000 + WARN - 1)),
            Sample("line", tokens(20_000, 20_000 + WARN)),
            Sample("refuse", tokens(20_000, 20_000 + HARD)),
            Sample("pass", tokens(20_000, 20_000 + HARD, tool="StructuredOutput")),
            Sample("pass", tokens(20_000, 20_000 + HARD, tool="Bash",
                                  tool_input={"command": "moxi repo rules"})),
            Sample("pass", scoped("1x", below=True)),
            Sample("line", scoped("1x")),
            Sample("refuse", scoped("1.5x")),
            Sample("line", scoped("1x", model=MINE, row=MINE_ROW)),
            Sample("refuse", scoped("1.5x", model=MINE, row=MINE_ROW)),
            Sample("raise", unpriced),
            Sample("raise", unread),
        ],
        "stop": [
            Sample("pass", stamped()),
            Sample("refuse", stamped(90_000)),
            Sample("refuse", stamped(90_000, text='[stop]\ndeny_text = "Stopped at {mark}."\n')),
            Sample("pass", stamped(90_000, tool="Bash",
                                   tool_input={"command": "make handoff"},
                                   text='[stop]\nallow_commands = [["make", "handoff"]]\n')),
            Sample("raise", stamped(model=NOBODY, reads=False)),
        ],
    }, left_out={"ceiling": {
        "ceiling.handoff_roots": "folders on the user's machine, which another machine "
                                 "has its own of",
        "ceiling.max_age_days": "how long markers are kept: at a day or more it sweeps "
                                "only an agent whose markers sat unchanged that long",
        "ceiling.work_roots": "folders on the user's machine, which another machine has "
                              "its own of",
    }})


class FloorGuard:
    """A stand-in for moxi-turns 0.2.11's `Guard`: it takes only the fields that release
    knows, as its dataclass does."""

    def __init__(self, name, calls, **fields):
        unknown = sorted(set(fields) - set(FLOOR_FIELDS))
        if unknown:
            raise TypeError(f"Guard() got an unexpected keyword argument {unknown[0]!r}")
        self.name, self.calls, self.fields = name, calls, fields


def test_its_guards_load_with_the_lowest_turns_it_admits(monkeypatch):
    """A stand-in for 0.2.11's loader, which reads `GUARDS` alone and knows no
    `SETTING_KEYS` or `LOG_ONLY_BREAKS`: the file runs on its `Guard` and gives a tuple of
    them, and the names it sets beside them are left for a loader that reads them."""
    real = modules.load

    def floor(name, **kwargs):
        if name == "turns":
            return SimpleNamespace(ok=True, state="present", reason=None,
                                   api=SimpleNamespace(Guard=FloorGuard))
        return real(name, **kwargs)

    monkeypatch.setattr(modules, "load", floor)
    spec = importlib.util.spec_from_file_location("moxi_usage._floor_guards",
                                                  guards.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = module.GUARDS
    assert isinstance(rows, tuple) and rows
    assert all(isinstance(g, FloorGuard) for g in rows)
    assert [g.name for g in rows] == [g.name for g in guards.GUARDS]
    assert all(g.fields.get("deadline_ms", 1) <= FLOOR_MAX_WAIT_MS for g in rows)
    assert rows[0].fields["deadline_ms"] == 2000
    assert module.LOG_ONLY_BREAKS == ("ceiling", "stop")
