"""The endpoint's guard runner: the shared matching cases, each harness's table, the judges'
lanes, deadlines and breaks, the doctor's records, and `/ask/guard` and the `guards` line
on the Claude leg."""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi_dev.testing import toml_string

import moxi_turns
from claude_runner import FakeRunner, pipe_pair, post
from conftest import write_config
from moxi_turns import claude_leg as leg
from moxi_turns import protocol
from moxi_turns.claude_endpoint import ClaudeHarness
from moxi_turns.endpoint import Endpoint
from moxi_turns.guards import (Allow, Deny, Found, Guard, Loaded, On, Problem, Prompt,
                               ToolCall, regex_problem)
from moxi_turns.guards.run import (GUARD_WORKERS, STILL_JUDGING, Answer, Entry, GuardRunner,
                                   break_deny, break_line, decide, entry_for, load_line)
from moxi_turns.listeners import Registry

CASES_PATH = (Path(__file__).resolve().parents[1] / "src" / "moxi_turns" / "claude"
              / "moxi-turns" / "tests" / "guard-cases.json")
CASES = json.loads(CASES_PATH.read_text())
DECLARED = {d["id"]: d for d in CASES["guards"]}
ORDER = [d["id"] for d in CASES["guards"]]


def _never(call):                        # the case table's judge target; never called
    raise AssertionError("the case table's judges are never called")


def case_found(d: dict) -> Found:
    g = Guard(name=d["id"].split(".", 1)[1],
              calls={h: tuple(p) for h, p in d["calls"].items()}, who=d["who"],
              match=d["match"], match_flags=d["match_flags"],
              judge="test_guard_run:_never" if d["judge"] else None, deny=d["deny"],
              wants=tuple(d["wants"]), on_error=d["on_error"], deadline_ms=d["deadline_ms"])
    return Found(d["id"], g, "module", module="t")


def leg_entry(d: dict, harness: str, max_wait: int) -> dict | None:
    """The case table's own rule for a harness's table entry."""
    if harness not in d["calls"]:
        return None
    out = {k: d[k] for k in ("id", "who", "match", "match_flags", "judge", "deny", "wants",
                             "on_error")}
    return {**out, "calls": d["calls"][harness],
            "deadline_ms": min(d["deadline_ms"], max_wait), "step": "call", "log_only": False}


# -- the shared cases --------------------------------------------------------------------

def test_the_case_table_is_plain_json_with_what_both_matchers_need():
    assert isinstance(CASES["max_wait_ms"], int)
    assert len(set(ORDER)) == len(ORDER)
    for c in CASES["cases"]:
        assert set(c) >= {"name", "harness", "tool", "agent", "input", "on", "covering",
                          "decision"}
        assert c["decision"] in ("next", "deny", "ask")
        assert set(c["on"]) <= set(ORDER) and set(c["covering"]) <= set(c["on"])
        assert ("deny" in c) == (c["decision"] == "deny")
        assert ("ask" in c) == (c["decision"] == "ask")
    names = [c["name"] for c in CASES["cases"]]
    assert len(set(names)) == len(names)


def test_the_typescript_copy_of_the_case_table_holds_the_same_value():
    # The runner's tests can't read files, so they import a .ts copy of the table.
    text = CASES_PATH.with_suffix(".ts").read_text()
    head = "\nexport default "
    assert head in text, "guard-cases.ts must hold a line `export default ` then the JSON"
    assert json.loads(text[text.index(head) + len(head):]) == CASES


def test_every_guard_of_the_case_table_is_sound_and_its_regexes_are_in_the_subset():
    for d in CASES["guards"]:
        f = case_found(d)
        assert f.guard.problems("module") == [], d["id"]
        for rx in (d["match"] or {}).values():
            assert regex_problem(rx) is None, rx
        # Codex names are canonical only: no alias the loader would refuse.
        assert not set(d["calls"].get("codex", ())) & {"Agent", "Write", "Edit"}


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_the_runner_builds_each_harness_table_as_the_case_table_says(harness):
    founds = [case_found(d) for d in CASES["guards"]]
    runner = GuardRunner(harness, settings=lambda: ([], CASES["max_wait_ms"]),
                         load=lambda on: Loaded(on=tuple(On(f, ("list",)) for f in founds)),
                         record=lambda *a: None, clear=lambda k: None)
    try:
        want = [e for e in (leg_entry(d, harness, CASES["max_wait_ms"])
                            for d in CASES["guards"]) if e is not None]
        assert runner.reload() == want
        assert runner.table() == want
        assert json.loads(json.dumps(want)) == want
    finally:
        runner.close()


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_a_shared_matching_case(case):
    on = [i for i in ORDER if i in case["on"]]
    entries = [e for e in (entry_for(On(case_found(DECLARED[i]), ("list",)), case["harness"],
                                     CASES["max_wait_ms"]) for i in on) if e is not None]
    got = decide(entries, case["tool"], case["agent"], case["input"])
    assert list(got.covering) == case["covering"]
    assert got.verdict == case["decision"]
    if case["decision"] == "deny":
        assert got.deny == case["deny"]
    if case["decision"] == "ask":
        assert list(got.ask) == case["ask"]


# -- a rig of judges -----------------------------------------------------------------------

def judged(name: str, fn, *, calls=("Bash",), **kw) -> Found:
    """A guard whose judge is `fn`, resolved in its file's namespace."""
    g = Guard(name=name, calls={"claude": tuple(calls)}, judge=":j", **kw)
    return Found(f"t.{name}", g, "py", path="/g/t.py", space=SimpleNamespace(j=fn))


def data_only(name: str, deny: str, *, calls=("Bash",)) -> Found:
    return Found(f"t.{name}", Guard(name=name, calls={"claude": tuple(calls)}, deny=deny),
                 "py", path="/g/t.py")


class Rig:
    def __init__(self, *founds: Found, max_wait: int = 3000, problems=()):
        self.founds = list(founds)
        self.max_wait = max_wait
        self.problems = tuple(problems)
        self.records: list[tuple] = []
        self.runner = GuardRunner(
            "claude", settings=lambda: ([], self.max_wait),
            load=lambda on: Loaded(on=tuple(On(f, ("list",)) for f in self.founds),
                                   problems=self.problems),
            record=lambda text, key, fix: self.records.append(("record", text, key, fix)),
            clear=lambda key: self.records.append(("clear", key)))
        self.runner.reload()

    def call(self, *, tool="Bash", agent=None, tool_input=None, prompts=()) -> ToolCall:
        return ToolCall("claude", "s-1", agent, tool, "tu-1",
                        {"command": "x"} if tool_input is None else tool_input, "/w", None,
                        {"HOME": "/h"}, tuple(prompts))

    def ask(self, *ids: str, **kw) -> Answer:
        return self.runner.ask(self.call(**kw), list(ids) or [f.id for f in self.founds])

    def written(self) -> list[tuple]:
        assert self.runner.flush(5)
        return list(self.records)


@pytest.fixture
def rig():
    made: list[Rig] = []
    gates: list[threading.Event] = []

    def make(*founds, **kw) -> Rig:
        r = Rig(*founds, **kw)
        made.append(r)
        return r

    make.gate = lambda: gates.append(threading.Event()) or gates[-1]
    yield make
    for g in gates:
        g.set()
    for r in made:
        r.runner.close()


def asks_at_once(r: Rig, n: int, **kw) -> tuple[list[Answer], list[float]]:
    answers: list = [None] * n
    took: list = [None] * n
    start = threading.Barrier(n)

    def one(i: int) -> None:
        start.wait()
        t0 = time.monotonic()
        answers[i] = r.ask(**kw)
        took[i] = time.monotonic() - t0

    threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    return answers, took


def guard_threads(guard_id: str) -> int:
    return sum(1 for t in threading.enumerate() if t.name == f"turns-guard-{guard_id}")


# -- answers -----------------------------------------------------------------------------

def test_allow_with_a_line_none_and_deny(rig):
    r = rig(judged("a", lambda c: Allow("mind the size")), judged("n", lambda c: None),
            judged("e", lambda c: Allow()))
    assert r.ask() == Answer(None, ("mind the size",), (), ())
    r = rig(judged("d", lambda c: Deny("not here")), judged("a", lambda c: Allow("x")))
    got = r.ask()
    assert got.deny == "not here"
    assert got.to_leg() == {"deny": "not here", "lines": ["x"], "broken": []}


def test_a_refusal_is_handed_over_as_its_judge_returns_and_changes_no_answer(rig):
    gate, told = rig.gate(), []

    def heard(reason: str) -> None:
        told.append(reason)
        gate.set()

    # `slow` lets the call through only once the refusal was handed over.
    r = rig(judged("slow", lambda c: Allow("x") if gate.wait(5) else None, deadline_ms=6000),
            judged("no", lambda c: Deny("not here")), max_wait=6000)
    got = r.runner.ask(r.call(), ["t.slow", "t.no"], on_refused=heard)
    assert told == ["not here"] and got.lines == ("x",)
    assert r.ask() == got
    # An allow and a broken judge hand over nothing.
    r = rig(judged("a", lambda c: Allow("x")), judged("b", _raise, on_error="deny"))
    assert r.runner.ask(r.call(), ["t.a", "t.b"], on_refused=heard) == r.ask()
    assert told == ["not here"]


def test_a_data_only_guard_asked_by_id_refuses_with_its_text(rig):
    r = rig(data_only("no", "no shell here"))
    assert r.ask().deny == "no shell here"


def test_an_id_not_on_the_table_is_skipped(rig):
    r = rig(judged("a", lambda c: Deny("x")))
    assert r.ask("t.gone") == Answer()


def test_only_a_guard_that_wants_prompts_gets_them(rig):
    seen = {}
    r = rig(judged("p", lambda c: seen.__setitem__("p", c.prompts), wants=("prompts",)),
            judged("q", lambda c: seen.__setitem__("q", c.prompts)))
    prompts = (Prompt("composer", "may I ask?"),)
    r.ask(prompts=prompts)
    assert seen == {"p": prompts, "q": ()}


# -- breaks ------------------------------------------------------------------------------

class Boom(Exception):
    pass


def _raise(call):
    raise Boom("judge fell over")


@pytest.mark.parametrize("fn, why", [
    (_raise, "it raised Boom: judge fell over"),
    (lambda c: 5, "it answered int, not None, Allow or Deny"),
    (lambda c: "deny", "it answered str, not None, Allow or Deny"),
    (lambda c: Allow(3), "it answered Allow with a line that is int, not text"),
    (lambda c: Deny(""), "it answered Deny with no reason"),
], ids=["raise", "int", "str", "allow-int", "deny-empty"])
def test_a_break_lets_the_call_through_with_the_agents_line_and_a_record(rig, fn, why):
    r = rig(judged("b", fn))
    got = r.ask()
    assert got.deny is None and got.lines == ()
    assert got.broken == (break_line("t.b", why),)
    assert got.broken[0] == f"[turns] guard t.b could not check this call ({why}); it ran unchecked."
    assert [(b.id, b.why, b.denied) for b in got.breaks] == [("t.b", why, False)]
    assert r.written() == [("record", f"guard t.b could not check a Bash call on claude "
                            f"({why}); the call ran unchecked", "guard:t.b",
                            "moxi config set turns guards.run --remove /g/t.py")]


def module_pair(fn, **kw) -> tuple[Found, Found]:
    """Two guards of one module's file, both judged by `fn`: `quiet`, which the file names
    in `LOG_ONLY_BREAKS`, and `loud`, which it doesn't."""
    quiet = Guard(name="quiet", calls={"claude": ("Bash",)}, judge=":j", **kw)
    loud = Guard(name="loud", calls={"claude": ("Bash",)}, judge=":j", **kw)
    space = SimpleNamespace(j=fn, GUARDS=(quiet, loud), LOG_ONLY_BREAKS=("quiet",))
    return (Found("m.quiet", quiet, "module", module="m", space=space),
            Found("m.loud", loud, "module", module="m", space=space))


@pytest.mark.parametrize("fn, why", [
    (_raise, "it raised Boom: judge fell over"),
    (lambda c: 5, "it answered int, not None, Allow or Deny"),
    ("late", "it took longer than 80 ms"),
], ids=["raise", "nonsense", "late"])
def test_a_log_only_guards_break_gives_no_line_and_keeps_its_record(rig, fn, why):
    gate = rig.gate()
    judge = (lambda c: gate.wait(5)) if fn == "late" else fn
    r = rig(*module_pair(judge, deadline_ms=80))
    assert [e["log_only"] for e in r.runner.table()] == [True, False]
    got = r.ask()
    assert got.deny is None and got.lines == ()
    assert got.broken == (break_line("m.loud", why),)
    assert [(b.id, b.why, b.denied, b.log_only) for b in got.breaks] == [
        ("m.quiet", why, False, True), ("m.loud", why, False, False)]
    records = [w for w in r.written() if w[0] == "record"]
    assert [w[2] for w in records] == ["guard:m.quiet", "guard:m.loud"]
    assert why in records[0][1] and records[0][1].endswith("the call ran unchecked")


def test_a_log_only_guard_with_on_error_deny_still_refuses(rig):
    for first in (0, 1):
        pair = module_pair(_raise, on_error="deny")
        r = rig(pair[first], pair[1 - first])
        got = r.ask()
        why = "it raised Boom: judge fell over"
        assert got.deny == break_deny(pair[first].id, why) and got.broken == ()
        assert [b.denied for b in got.breaks] == [True, True]


def test_a_log_only_guards_clean_judge_clears_its_record(rig):
    state = {"fail": True}

    def fn(call):
        if state["fail"]:
            raise Boom("broken")

    r = rig(module_pair(fn)[0])
    assert r.ask().broken == ()
    state["fail"] = False
    assert r.ask() == Answer()
    assert [w[0] for w in r.written()] == ["record", "clear"]


def test_on_error_deny_refuses_with_the_guard_and_the_reason(rig):
    r = rig(judged("b", _raise, on_error="deny"))
    got = r.ask()
    why = "it raised Boom: judge fell over"
    assert got.deny == break_deny("t.b", why)
    assert got.deny == f"turns could not check this call with guard t.b ({why})"
    assert got.broken == ()
    assert r.written()[0][1].endswith("the call was refused")


def test_an_overrun_breaks_at_the_deadline(rig):
    gate = rig.gate()
    r = rig(judged("slow", lambda c: gate.wait(5), deadline_ms=80))
    t0 = time.monotonic()
    got = r.ask()
    took = time.monotonic() - t0
    assert got.broken == (break_line("t.slow", "it took longer than 80 ms"),)
    assert 0.07 <= took < 0.5


def test_the_deadline_is_clamped_to_max_wait(rig):
    gate = rig.gate()
    r = rig(judged("slow", lambda c: gate.wait(5), deadline_ms=2000), max_wait=60)
    assert r.runner.table()[0]["deadline_ms"] == 60
    t0 = time.monotonic()
    assert r.ask().broken == (break_line("t.slow", "it took longer than 60 ms"),)
    assert time.monotonic() - t0 < 0.5


def test_an_unloadable_module_breaks_every_call_and_is_named_once_at_the_next_ready(rig):
    g = Guard(name="gone", calls={"claude": ("Bash",)}, judge="no_such_guard_module_x:fn")
    r = rig(Found("t.gone", g, "module", module="t"))
    got = r.ask()
    assert len(got.breaks) == 1
    why = got.breaks[0].why
    assert why.startswith("its module did not load: ModuleNotFoundError")
    assert r.ask().breaks[0].why == why          # dead for this table
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and not r.runner._notes:
        time.sleep(0.01)
    assert r.runner.take_notes() == [load_line("t.gone", why)]
    r.runner.reload()
    time.sleep(0.1)
    assert r.runner.take_notes() == []              # once per reason


def test_other_guards_covering_the_call_are_unaffected(rig):
    r = rig(judged("b", _raise), judged("a", lambda c: Allow("line")))
    got = r.ask()
    assert got.deny is None and got.lines == ("line",)
    assert got.broken == (break_line("t.b", "it raised Boom: judge fell over"),)
    r = rig(judged("b", _raise), judged("d", lambda c: Deny("no")))
    assert r.ask().deny == "no"


def test_the_record_stands_until_the_next_clean_judge_clears_it(rig):
    state = {"fail": True}

    def fn(call):
        if state["fail"]:
            raise Boom("x")
        return None

    r = rig(judged("f", fn))
    r.ask()
    state["fail"] = False
    r.ask()
    r.ask()                                        # clean again: no second clear
    state["fail"] = True
    r.ask()
    r.ask()                                        # a newer record replaces the older
    state["fail"] = False
    r.ask()
    kinds = [(w[0], w[2] if w[0] == "record" else w[1]) for w in r.written()]
    assert kinds == [("record", "guard:t.f"), ("clear", "guard:t.f"),
                     ("record", "guard:t.f"), ("record", "guard:t.f"),
                     ("clear", "guard:t.f")]


def test_the_first_clean_judge_clears_a_record_an_earlier_endpoint_left(rig):
    r = rig(judged("c", lambda c: None))
    r.ask()
    r.ask()
    assert r.written() == [("clear", "guard:t.c")]


def test_records_reach_the_doctor(turns_env):
    from moxi import doctor, paths

    state = {"fail": True}

    def fn(call):
        if state["fail"]:
            raise Boom("broken")

    f = judged("real", fn)
    runner = GuardRunner("claude", settings=lambda: ([], 3000),
                         load=lambda on: Loaded(on=(On(f, ("list",)),)))
    try:
        runner.reload()
        runner.ask(ToolCall("claude", "s", None, "Bash", input={"command": "x"}), ["t.real"])
        assert runner.flush(5)
        path = paths._layout("turns").state_dir() / doctor.RECORDS_FILE
        assert str(path).startswith(os.environ["MOXI_TURNS_STATE_HOME"])
        records = json.loads(path.read_text())
        assert "it raised Boom: broken" in records["guard:t.real"]["text"]
        assert records["guard:t.real"]["fix"] == "moxi config set turns guards.run --remove /g/t.py"
        state["fail"] = False
        runner.ask(ToolCall("claude", "s", None, "Bash", input={"command": "x"}), ["t.real"])
        assert runner.flush(5)
        assert "guard:t.real" not in json.loads(path.read_text())
    finally:
        runner.close()


# -- lanes and bounds --------------------------------------------------------------------

def test_four_hung_judges_then_a_new_call_breaks_at_once(rig):
    gate = rig.gate()
    r = rig(judged("h", lambda c: gate.wait(10) and None, deadline_ms=300))
    answers, took = asks_at_once(r, GUARD_WORKERS)
    assert all(a.broken == (break_line("t.h", "it took longer than 300 ms"),)
               for a in answers)
    assert guard_threads("t.h") == GUARD_WORKERS
    t0 = time.monotonic()
    got = r.ask()
    assert time.monotonic() - t0 < 0.15             # not its 300 ms
    assert got.broken == (break_line("t.h", STILL_JUDGING),)
    # A new table keeps the guard's lane: no new threads for a hung guard.
    r.runner.reload()
    t0 = time.monotonic()
    assert r.ask().broken == (break_line("t.h", STILL_JUDGING),)
    assert time.monotonic() - t0 < 0.15
    assert guard_threads("t.h") == GUARD_WORKERS
    gate.set()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline and r.ask().broken:
        time.sleep(0.02)
    assert r.ask().broken == ()                    # the threads freed; judged again


def test_a_call_whose_deadline_passes_while_it_waits_for_a_thread_breaks(rig):
    gate = rig.gate()
    r = rig(judged("w", lambda c: gate.wait(10) and None, deadline_ms=2000))
    held: list = []
    threads = [threading.Thread(target=lambda: held.append(r.ask())) for _ in range(4)]
    for t in threads:
        t.start()
    time.sleep(0.1)
    # A shorter deadline from a new table: the four running judges are not hung, so the
    # fifth call waits, and breaks when its own deadline passes.
    r.max_wait = 150
    r.runner.reload()
    t0 = time.monotonic()
    got = r.ask()
    took = time.monotonic() - t0
    assert got.broken == (break_line("t.w", STILL_JUDGING),)
    assert 0.13 <= took < 0.6
    gate.set()
    for t in threads:
        t.join(5)
    assert [a.broken for a in held] == [()] * 4    # each judged, none broken


def test_a_waiting_call_is_judged_when_a_thread_frees_in_time(rig):
    r = rig(judged("q", lambda c: time.sleep(0.1), deadline_ms=1000))
    answers, took = asks_at_once(r, GUARD_WORKERS + 1)
    assert [a.breaks for a in answers] == [()] * 5
    assert max(took) >= 0.18                       # the fifth waited for a thread


# -- the ceiling's surface ---------------------------------------------------------------

def ceiling(fn, **kw) -> Found:
    g = Guard(name="ceiling", calls={"claude": ("*",), "codex": ("*",)}, who="agents",
              judge=":j", **kw)
    return Found("t.ceiling", g, "py", path="/g/c.py", space=SimpleNamespace(j=fn))


def test_the_ceilings_declaration_warns_then_refuses(rig):
    count = {"n": 0}

    def judge(call):
        count["n"] += 1
        assert call.agent_id == "a-1" and call.harness == "claude"
        return Allow("you are near your ceiling") if count["n"] == 1 else Deny("over the ceiling")

    r = rig(ceiling(judge))
    entries = r.runner.entries
    assert decide(entries, "Read", None, {}).verdict == "next"
    assert decide(entries, "Read", "a-1", {}).ask == ("t.ceiling",)
    assert r.ask(tool="Read", agent="a-1").lines == ("you are near your ceiling",)
    assert r.ask(tool="Read", agent="a-1").deny == "over the ceiling"


@pytest.mark.parametrize("n", [4, 8])
def test_parallel_subagent_calls_are_each_judged_inside_the_deadline(rig, n):
    live = {"now": 0, "most": 0}
    lock = threading.Lock()

    def judge(call):
        with lock:
            live["now"] += 1
            live["most"] = max(live["most"], live["now"])
        time.sleep(0.05)
        with lock:
            live["now"] -= 1
        return Allow(f"seen {call.agent_id}")

    r = rig(ceiling(judge))
    answers, took = asks_at_once(r, n, tool="Bash", agent="a-1")
    assert [a.breaks for a in answers] == [()] * n
    assert all(a.lines == ("seen a-1",) for a in answers)
    assert max(took) < 0.5                          # each inside its 500 ms
    assert live["most"] <= GUARD_WORKERS


# -- the table from the loader -----------------------------------------------------------

def test_a_guard_on_the_list_that_does_not_load_is_named_once(rig):
    problems = (Problem("t.bad", "shape", "who 'x' must be one of any, main, agents", on=True),
                Problem("t.off", "shape", "deny must be text", on=False),
                Problem("t.sw", "switch", "switch t a.b reads off: no such key", on=True),
                Problem("nope.x", "missing", "module nope offers no guards", on=True))
    r = rig(problems=problems)
    assert r.runner.take_notes() == [
        load_line("t.bad", "who 'x' must be one of any, main, agents"),
        load_line("nope.x", "module nope offers no guards")]
    r.runner.reload()
    assert r.runner.take_notes() == []
    assert load_line("t.bad", "x") == \
        "[turns] guard t.bad could not load (x); the calls it covers run unchecked."


def test_the_table_comes_from_turns_config_and_custom_files(turns_env, tmp_path):
    toml = tmp_path / "mine.toml"
    toml.write_text('[[guard]]\nname = "no-push"\ncalls = { claude = ["Bash"] }\n'
                    'match = { command = "git push" }\ndeny = "no pushes"\n'
                    'deadline_ms = 900\n')
    py = tmp_path / "judged.py"
    py.write_text("from moxi_turns.guards import Guard, Deny\n"
                  "def j(call):\n    return Deny('judged ' + call.input['command'])\n"
                  "GUARDS = (Guard(name='j', calls={'claude': ('Bash',), 'codex': ('Bash',)},"
                  " judge=':j', deadline_ms=900),)\n")
    write_config(turns_env, f'[guards]\nrun = [{toml_string(toml)}, {toml_string(py)}]\n'
                            'max_wait_ms = 250\n')
    runner = GuardRunner("claude", env=dict(os.environ))
    try:
        table = runner.reload()
        assert [(e["id"], e["calls"], e["judge"], e["deadline_ms"]) for e in table] == [
            ("file:mine.no-push", ["Bash"], False, 250), ("file:judged.j", ["Bash"], True, 250)]
        got = runner.ask(ToolCall("claude", "s", None, "Bash", input={"command": "ls"}),
                         ["file:judged.j"])
        assert got.deny == "judged ls"
    finally:
        runner.close()


#: How many times `counted_sessions` was asked, and what it answers.
SESSIONS_ASKED = []
SESSIONS_ANSWER = {"value": True}


def counted_sessions(env):
    SESSIONS_ASKED.append(env.get("TEST_GUARD_STAMP"))
    return SESSIONS_ANSWER["value"]


def test_a_sessions_function_is_asked_once_and_kept_across_reloads(turns_env, monkeypatch,
                                                                   caplog):
    from moxi_turns import guards

    real = guards.load
    rows = [Guard("kept", {"claude": ("Bash",)}, deny="no",
                  sessions="test_guard_run:counted_sessions"),
            Guard("broken", {"claude": ("Read",)}, deny="no",
                  sessions="nowhere_at_all.mod:fn")]

    def load(on, **kw):
        return real(on, entries=[SimpleNamespace(name="mod", load=lambda: SimpleNamespace(
            GUARDS=rows))], switches=lambda module, key: (False, None), **kw)

    monkeypatch.setattr(guards, "load", load)
    SESSIONS_ASKED.clear()
    SESSIONS_ANSWER["value"] = True
    runner = GuardRunner("claude", env={"TEST_GUARD_STAMP": "1"},
                         settings=lambda: ([], 3000))
    try:
        with caplog.at_level("WARNING", logger="moxi.turns.guards"):
            assert [e["id"] for e in runner.reload()] == ["mod.kept"]
            SESSIONS_ANSWER["value"] = False
            assert [e["id"] for e in runner.reload()] == ["mod.kept"]
        assert runner.entries[0].by == ("sessions",)
        assert SESSIONS_ASKED == ["1"]
        said = [r.getMessage() for r in caplog.records
                if "nowhere_at_all.mod:fn reads off" in r.getMessage()]
        assert len(said) == 1
    finally:
        runner.close()
    # A new runner is a new session: it asks again.
    other = GuardRunner("claude", env={}, settings=lambda: ([], 3000))
    try:
        assert other.reload() == [] and SESSIONS_ASKED == ["1", None]
    finally:
        other.close()


def test_a_guard_on_by_its_sessions_function_alone_has_no_off_fix():
    from moxi_turns.guards.run import _off_fix

    g = Guard("g", {"claude": ("Bash",)}, deny="no", switch="mod.sw", sessions="a.b:c")
    found = Found("mod.g", g, "module", module="mod")
    assert _off_fix(Entry.of("mod.g", {"calls": ["Bash"]}, found=found,
                             by=("sessions",))) is None
    assert _off_fix(Entry.of("mod.g", {"calls": ["Bash"]}, found=found,
                             by=("switch", "sessions"))) == "moxi config set mod mod.sw false"


# -- on the Claude leg -------------------------------------------------------------------

@pytest.fixture
def leg_rig(turns_env, rig):
    made = []

    def make(*founds, problems=(), env=None):
        r = rig(*founds, problems=problems)
        rd, w = pipe_pair()
        harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work", guards=r.runner)
        ep = Endpoint(harness, registry=Registry(), env=env)
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        harness.first_line()
        runner.wait_first()
        runner.session("s-1")
        ep.open()
        made.append((ep, w))
        return ep, runner, r

    yield make
    for ep, w in made:
        ep.stop("the test ended")
        w.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_the_hello_carries_claudes_table_and_the_leg_is_6(leg_rig):
    ep, runner, r = leg_rig(judged("a", lambda c: None, match={"command": "rm"}),
                            data_only("b", "no", calls=("Agent",)))
    assert leg.LEG == 6 and runner.first["leg"] == 6
    assert leg.PATH_GUARD == "/ask/guard" and leg.PATH_GUARD in leg.PATHS
    assert runner.first["guards"] == [
        {"id": "t.a", "calls": ["Bash"], "who": "any", "match": {"command": "rm"},
         "match_flags": "", "judge": True, "deny": "", "wants": [], "on_error": "allow",
         "deadline_ms": 500, "step": "call", "log_only": False},
        {"id": "t.b", "calls": ["Agent"], "who": "any", "match": None, "match_flags": "",
         "judge": False, "deny": "no", "wants": [], "on_error": "allow", "deadline_ms": 500,
         "step": "call", "log_only": False}]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_the_hello_and_each_guards_line_say_whether_the_config_read_and_what_stands_in(
        leg_rig):
    ep, runner, r = leg_rig(judged("a", lambda c: None))
    assert runner.first["guards_ok"] is True and runner.first["stand_in"] == []
    # removal on whose guard doesn't load: its fact stands in from the next table.
    r.problems = (Problem("turns.removal", "load", "it does not load", on=True),)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                   "session_id": "s-1"})
    line = runner.guards_lines.get(timeout=2)
    assert line["guards_ok"] is True and line["stand_in"] == ["removal"]
    assert [e["id"] for e in line["table"]] == ["t.a"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_each_ready_sends_the_table_again_and_names_a_load_failure_once(leg_rig):
    problem = Problem("t.bad", "load", "the file does not load: OSError: gone", on=True)
    ep, runner, r = leg_rig(judged("a", lambda c: None), problems=(problem,))
    # Read at the first line, and said at the first ready.
    answer = runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                            "session_id": "s-1"})
    assert runner.tables.get(timeout=2) == r.runner.table()
    assert answer["context"] == load_line("t.bad", problem.reason)
    r.founds.append(data_only("new", "no"))
    answer = runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear",
                                            "session_id": "s-2"})
    assert [e["id"] for e in runner.tables.get(timeout=2)] == ["t.a", "t.new"]
    assert answer["context"] is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_ask_guard_builds_the_call_from_the_leg_and_the_endpoint(leg_rig):
    seen = {}

    def judge(call):
        seen["call"] = call
        return Allow("checked")

    ep, runner, r = leg_rig(judged("a", judge, wants=("prompts",)),
                            env={**os.environ, "MOXI_GUARD_TEST": "1"})
    answer = runner.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "tool_use_id": "tu-9", "agentId": "a-4",
                 "input": {"command": "rm -rf x"},
                 "prompts": [{"origin": "composer", "text": "go"}, {"text": "bare"}, 5]},
        "guards": ["t.a"]})
    assert answer == {"ok": True, "lines": ["checked"], "broken": []}
    c = seen["call"]
    assert (c.harness, c.session_id, c.agent_id, c.tool, c.tool_use_id) == \
        ("claude", "s-1", "a-4", "Bash", "tu-9")
    assert c.input == {"command": "rm -rf x"} and c.cwd == "/work"
    assert c.env["MOXI_GUARD_TEST"] == "1"
    assert c.prompts == (Prompt("composer", "go"), Prompt(None, "bare"))
    answer = runner.post(leg.PATH_GUARD, {"call": {"tool": "Bash", "input": {}},
                                          "guards": ["t.a"]})
    assert seen["call"].agent_id is None and seen["call"].tool_use_id is None


@pytest.mark.parametrize(("given", "want"), [
    ("/work/moved", "/work/moved"),
    ("/", "/"),
    (None, "/work"),
    ("", "/work"),
    ("moved", "/work"),
    ("./moved", "/work"),
    (7, "/work"),
    (["/x"], "/work"),
], ids=["absolute", "root", "none", "empty", "relative", "dot-relative", "number", "list"])
@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_ask_guard_takes_an_absolute_cwd_from_the_ask_else_the_launch_dir(
        leg_rig, given, want):
    seen = {}

    def judge(call):
        seen["cwd"] = call.cwd

    ep, runner, r = leg_rig(judged("a", judge))
    call = {"tool": "Bash", "input": {"command": "x"}}
    if given is not None:
        call["cwd"] = given
    answer = runner.post(leg.PATH_GUARD, {"call": call, "guards": ["t.a"]})
    assert answer == {"ok": True, "lines": [], "broken": []}
    assert seen["cwd"] == want


@pytest.mark.parametrize("body", [
    {"guards": ["t.a"]},
    {"call": {"tool": ""}, "guards": ["t.a"]},
    {"call": {"tool": "Bash", "input": "rm"}, "guards": ["t.a"]},
    {"call": {"tool": "Bash"}},
    {"call": {"tool": "Bash"}, "guards": ["t.a", 3]},
], ids=["no-call", "no-tool", "input-not-object", "no-guards", "bad-id"])
@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_malformed_ask_is_400(leg_rig, body):
    ep, runner, r = leg_rig(judged("a", lambda c: None))
    status, answer = post(runner.mod_sock, leg.PATH_GUARD, body)
    assert status == 400 and answer["ok"] is False


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_an_ask_holds_its_request_thread_no_longer_than_its_deadline(leg_rig, rig):
    gate = rig.gate()
    ep, runner, r = leg_rig(judged("h", lambda c: gate.wait(10), deadline_ms=300))
    body = {"call": {"tool": "Bash", "input": {"command": "x"}}, "guards": ["t.h"]}
    took = []
    answers = []

    def one():
        t0 = time.monotonic()
        answers.append(runner.post(leg.PATH_GUARD, body))
        took.append(time.monotonic() - t0)

    threads = [threading.Thread(target=one) for _ in range(GUARD_WORKERS + 2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    # Every ask, the four judged and the two that waited, answers inside the deadline
    # plus the trip; each lets the call through with its line.
    assert len(answers) == GUARD_WORKERS + 2
    assert max(took) < 0.3 + 0.4
    reasons = sorted(a["broken"][0] for a in answers)
    assert reasons.count(break_line("t.h", "it took longer than 300 ms")) == GUARD_WORKERS
    assert reasons.count(break_line("t.h", STILL_JUDGING)) == 2
    t0 = time.monotonic()
    again = runner.post(leg.PATH_GUARD, body)       # every thread hung: at once
    assert time.monotonic() - t0 < 0.2
    assert again["broken"] == [break_line("t.h", STILL_JUDGING)]


# -- the ask step ------------------------------------------------------------------------

def test_the_ask_step_judges_only_its_own_entries_and_never_approves(rig):
    seen = []

    def at_ask(call):
        seen.append(call)
        return Allow("never shown")

    r = rig(judged("ask", at_ask, step="ask"), judged("call", lambda c: Deny("call only")))
    call = replace(r.call(), permission_mode="bypassPermissions")
    answer = r.runner.ask(call, ["t.ask", "t.call"], "ask")
    assert answer == Answer(None, (), (), ())
    assert seen[0].permission_mode == "bypassPermissions"
    # An Allow at the ask step is logged once per guard, and nothing else.
    r.runner.ask(call, ["t.ask"], "ask")
    assert r.runner._allowed_at_ask == {"t.ask"}
    # At the call step, the ask entry is skipped.
    assert r.runner.ask(r.call(), ["t.ask", "t.call"]).deny == "call only"
    assert len(seen) == 2


def test_the_ask_step_refuses_with_a_deny_or_a_data_only_guard(rig):
    r = rig(judged("j", lambda c: Deny("refused in bypass"), step="ask"))
    assert r.runner.ask(r.call(), ["t.j"], "ask").to_leg() == {
        "deny": "refused in bypass", "lines": [], "broken": []}
    d = Found("t.d", Guard(name="d", calls={"claude": ("*",)}, deny="no asks", step="ask"),
              "py", path="/g/t.py")
    r = rig(d)
    assert r.runner.ask(r.call(), ["t.d"], "ask").deny == "no asks"


def test_a_break_at_the_ask_step_leaves_the_ask_or_refuses_by_on_error(rig):
    def boom(call):
        raise RuntimeError("no")

    r = rig(judged("soft", boom, step="ask"), judged("hard", boom, step="ask",
                                                      on_error="deny"))
    soft = r.runner.ask(r.call(), ["t.soft"], "ask")
    assert soft.deny is None and soft.broken == () and soft.lines == ()
    assert soft.breaks[0].id == "t.soft"
    hard = r.runner.ask(r.call(), ["t.hard"], "ask")
    assert hard.deny == break_deny("t.hard", "it raised RuntimeError: no")
    assert r.runner.flush()
    texts = [rec[1] for rec in r.records if rec[0] == "record"]
    assert any("was left to the person" in t for t in texts)


def test_decide_matches_by_step():
    entries = [Entry.of("t.c", {"calls": ["Bash"], "judge": False, "deny": "c"}),
               Entry.of("t.a", {"calls": ["Bash"], "judge": False, "deny": "a",
                                "step": "ask"})]
    assert decide(entries, "Bash", None, {}).deny == "c"
    assert decide(entries, "Bash", None, {}, "ask").deny == "a"
    assert entries[1].to_leg()["step"] == "ask"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_ask_guard_at_the_ask_step_carries_the_mode_and_the_record_path(leg_rig):
    seen = {}

    def judge(call):
        seen["call"] = call
        return Deny("not in bypass")

    ep, runner, r = leg_rig(judged("a", judge, step="ask"))
    answer = runner.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "cd t && rm -rf *"}, "agentId": "a-1",
                 "cwd": "/work/t", "permission_mode": "bypassPermissions",
                 "transcript_path": "/t/s.jsonl"},
        "guards": ["t.a"], "step": "ask"})
    assert answer == {"ok": True, "deny": "not in bypass", "lines": [], "broken": []}
    c = seen["call"]
    assert (c.permission_mode, c.record_path, c.cwd, c.agent_id) == (
        "bypassPermissions", "/t/s.jsonl", "/work/t", "a-1")
    # The same guard is not asked at the call step.
    assert runner.post(leg.PATH_GUARD, {"call": {"tool": "Bash", "input": {}},
                                        "guards": ["t.a"]}) == {
        "ok": True, "lines": [], "broken": []}
    status, _ = post(runner.mod_sock, leg.PATH_GUARD, {"call": {"tool": "Bash"},
                                                        "guards": [], "step": "later"})
    assert status == 400


# -- the record of the last table ----------------------------------------------------------

@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_an_ask_step_entry_records_ask_step(leg_rig):
    from moxi_turns.guards import seen

    g = Guard(name="prompt", calls={"claude": ("*",)}, deny="no", step="ask")
    leg_rig(Found("t.prompt", g, "py", path="/g/t.py"))
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == {
        "removal": False, "no_nested_agents": False, "ask_step": True}


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_record_that_cant_be_written_costs_no_line(turns_env, rig, tmp_path, caplog):
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    r = rig(data_only("b", "no"))
    rd, w = pipe_pair()
    harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work", guards=r.runner,
                            seen_path=blocked / "guards-seen.json")
    ep = Endpoint(harness, registry=Registry())
    try:
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        assert harness.first_line()
        runner.wait_first()
        assert [e["id"] for e in runner.first["guards"]] == ["t.b"]
        assert "the record of the guard table was not written" in caplog.text
    finally:
        ep.stop("the test ended")
        w.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_config_that_wont_read_leaves_the_last_record_standing(turns_env, tmp_path,
                                                                   caplog):
    from moxi_turns.guards import seen

    path = tmp_path / "guards-seen.json"
    seen.write_record({"removal": True}, path=path, now=5.0)

    def unreadable():
        raise ValueError("turns.toml does not parse")
    runner = GuardRunner("claude", settings=unreadable,
                         load=lambda on: Loaded(problems=()))
    rd, w = pipe_pair()
    harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work", guards=runner, seen_path=path)
    ep = Endpoint(harness, registry=Registry())
    try:
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        fake = FakeRunner(rd)
        assert harness.first_line()
        fake.wait_first()
        assert fake.first["guards"] == [] and runner.config_ok is False
        assert fake.first["guards_ok"] is False and "removal" in fake.first["stand_in"]
        assert seen.read_record(path)["removal"] is True
        assert "turns' config does not read" in caplog.text
    finally:
        ep.stop("the test ended")
        w.close()
        runner.close()


import moxi_turns.guards as turns_guards  # noqa: E402 - beside the record's tests
from moxi_turns.guards import seen  # noqa: E402

SHIPPED = {g.name: Found(f"turns.{g.name}", g, "module", module="turns")
           for g in turns_guards.GUARDS}
ALL_ON = dict.fromkeys(seen.FACTS, True)
ALL_OFF = dict.fromkeys(seen.FACTS, False)


def ask_found(name="prompt", **kw) -> Found:
    g = Guard(name=name, calls={"claude": ("*",)}, deny="no", step="ask", **kw)
    return Found(f"file:t.{name}", g, "toml", path="/g/t.toml")


def facts_and_stand_in(loaded, last, *, config_ok=True):
    got = seen.facts(loaded, last, config_ok=config_ok)
    return got, seen.stand_in(got, loaded, config_ok=config_ok)


def test_facts_follow_what_is_configured_on_and_loaded_guards_are_backed():
    loaded = Loaded(on=(On(SHIPPED["removal"], ("switch",)),
                        On(SHIPPED["no-nested-agents"], ("list",)),
                        On(ask_found(), ("list",))))
    assert facts_and_stand_in(loaded, ALL_OFF) == (ALL_ON, [])
    assert facts_and_stand_in(Loaded(off=tuple(SHIPPED.values())), ALL_ON) == (ALL_OFF, [])


def test_removal_switched_off_writes_removal_false_whatever_the_record():
    loaded = Loaded(off=(SHIPPED["removal"],))
    assert seen.facts(loaded, ALL_ON, config_ok=True)["removal"] is False


@pytest.mark.parametrize("problem", [
    Problem("turns.removal", "shape", "calls is wrong", on=True),
    Problem("turns.removal", "load", "guards.run names turns.removal, but ...", on=True)])
def test_removal_on_whose_guard_fails_is_true_and_stands_in(problem):
    loaded = Loaded(problems=(problem,))
    for last in (None, ALL_OFF):
        got, standing = facts_and_stand_in(loaded, last)
        assert got["removal"] is True and standing == ["removal"]


def test_removal_on_whose_match_doesnt_compile_stands_in():
    bad = replace(SHIPPED["removal"].guard, match={"command": "("})
    loaded = Loaded(on=(On(Found("turns.removal", bad, "module", module="turns"),
                           ("switch",)),))
    got, standing = facts_and_stand_in(loaded, ALL_OFF)
    assert got["removal"] is True and standing == ["removal"]


@pytest.mark.parametrize("problem", [
    Problem("turns.removal", "switch", "switch turns guards.removal reads off: bad"),
    Problem("turns", "load", "its guards do not load: ImportError: x")])
def test_removal_that_cant_be_told_keeps_the_record_and_is_true_with_none(
        problem, monkeypatch):
    # In the load case turns' config doesn't read either, so its switches can't be told.
    monkeypatch.setattr(seen, "_own_switch", lambda gid, env: None)
    loaded = Loaded(off=(SHIPPED["removal"],) if problem.kind == "switch" else (),
                    problems=(problem,))
    assert facts_and_stand_in(loaded, {**ALL_ON, "removal": False})[0]["removal"] is False
    got, standing = facts_and_stand_in(loaded, None)
    assert got["removal"] is True and "removal" in standing
    got, standing = facts_and_stand_in(loaded, ALL_ON)
    assert got["removal"] is True and "removal" in standing


def test_when_turns_own_guards_dont_load_its_switches_say_what_is_on(turns_env):
    loaded = Loaded(problems=(Problem("turns", "load",
                                      "its guards do not load: ImportError: x"),))
    write_config(turns_env, "[guards]\nremoval = true\n")
    got, standing = facts_and_stand_in(loaded, ALL_OFF)
    assert got["removal"] is True and got["no_nested_agents"] is False
    assert "removal" in standing and "no_nested_agents" not in standing
    write_config(turns_env, "[guards]\nremoval = false\nno_nested_agents = true\n")
    got, standing = facts_and_stand_in(loaded, ALL_ON)
    assert got["removal"] is False and got["no_nested_agents"] is True
    assert "no_nested_agents" in standing and "removal" not in standing


def test_an_ask_step_file_that_doesnt_load_keeps_ask_step_and_stands_in():
    loaded = Loaded(problems=(Problem("/g/ask.py", "load", "the file does not load: x",
                                      on=True),))
    for last in (None, {**ALL_OFF, "ask_step": True}):
        got, standing = facts_and_stand_in(loaded, last)
        assert got["ask_step"] is True and standing == ["ask_step"]
    got, standing = facts_and_stand_in(loaded, ALL_OFF)
    assert got["ask_step"] is False and standing == []


def test_a_loaded_ask_step_guard_beside_a_broken_one_is_true_and_not_backed():
    loaded = Loaded(on=(On(ask_found(), ("list",)),),
                    problems=(Problem("/g/other.py", "load", "x", on=True),))
    got, standing = facts_and_stand_in(loaded, ALL_OFF)
    assert got["ask_step"] is True and standing == ["ask_step"]


def test_a_shipped_call_step_guard_that_fails_says_nothing_of_the_ask_step():
    loaded = Loaded(problems=(Problem("turns.removal", "shape", "x", on=True),))
    assert facts_and_stand_in(loaded, ALL_OFF)[0]["ask_step"] is False


def test_a_config_that_doesnt_read_takes_the_record_and_stands_in_for_each_true_fact():
    last = {**ALL_ON, "no_nested_agents": False}
    got, standing = facts_and_stand_in(Loaded(), last, config_ok=False)
    assert got == last and standing == ["removal", "ask_step"]
    assert facts_and_stand_in(Loaded(), None, config_ok=False) == (ALL_ON, list(seen.FACTS))


@pytest.mark.parametrize("harness,shell,spawns", [
    ("claude", "Bash", ("Agent", "Task")),
    ("codex", "Bash", ("spawn_agent", "collaborationspawn_agent")),
    ("opencode", "bash", ("task", "subagent")),
    ("opencode", "shell", ("task", "subagent"))])
def test_the_stand_ins_refuse_by_the_cover_rules_on_each_harness(harness, shell, spawns):
    entries = seen.stand_ins(ALL_ON, Loaded(), harness, config_ok=False)
    assert [e.id for e in entries] == ["stand-in:removal", "stand-in:no_nested_agents"]
    assert all(e.on_error == "deny" and not e.judge and e.step == "call" for e in entries)
    rm = decide(entries, shell, None, {"command": "rm -rf build"})
    assert rm.verdict == "deny" and rm.deny == seen.STAND_IN_REASONS["removal"]
    assert decide(entries, shell, None, {"command": "ls"}).verdict == "next"
    for tool in spawns:
        sub = decide(entries, tool, "sub-1", {"message": "go"})
        assert sub.deny == seen.STAND_IN_REASONS["no_nested_agents"], tool
        assert decide(entries, tool, None, {"message": "go"}).verdict == "next", tool


def test_no_stand_in_for_a_backed_or_false_fact():
    loaded = Loaded(on=(On(SHIPPED["removal"], ("switch",)),),
                    off=(SHIPPED["no-nested-agents"],))
    assert seen.stand_ins(seen.facts(loaded, None, config_ok=True), loaded, "codex",
                          config_ok=True) == []


def test_each_stand_in_reason_says_the_table_or_the_guard_didnt_load_and_what_to_do():
    for fact, reason in seen.STAND_IN_REASONS.items():
        assert reason.startswith("turns' guard table, or ") and "didn't load" in reason
        assert "operator" not in reason and "/home/" not in reason, fact


def test_the_runner_keeps_the_facts_and_writes_them_only_when_the_config_read(
        turns_env, tmp_path):
    path = tmp_path / "guards-seen.json"
    seen.write_record({**ALL_OFF, "removal": True}, path=path, now=5.0)
    problems = (Problem("turns.no-nested-agents", "shape", "x", on=True),)
    runner = GuardRunner("codex", settings=lambda: ([], 3000), seen_path=path,
                         load=lambda on: Loaded(on=(On(SHIPPED["removal"], ("switch",)),),
                                                problems=problems))
    try:
        assert runner.facts == ALL_ON                 # before the first load
        runner.reload()
        assert runner.facts == {**ALL_OFF, "removal": True, "no_nested_agents": True}
        assert runner.stand_in == ["no_nested_agents"]
        assert runner.record_facts() is True
        assert {k: seen.read_record(path)[k] for k in seen.FACTS} == runner.facts
        assert runner.take_notes() == [load_line("turns.no-nested-agents", "x",
                                                 refused=True)]
    finally:
        runner.close()

    def unreadable():
        raise ValueError("turns.toml does not parse")
    broken = GuardRunner("codex", settings=unreadable, seen_path=path,
                         load=lambda on: Loaded())
    try:
        before = seen.read_record(path)
        broken.reload()
        assert broken.facts == {**ALL_OFF, "removal": True, "no_nested_agents": True}
        assert broken.stand_in == ["removal", "no_nested_agents"]
        assert broken.record_facts() is False
        assert seen.read_record(path) == before         # the good write above stands
    finally:
        broken.close()


def test_a_loader_that_raises_keeps_the_records_facts_and_stands_in_for_them(
        turns_env, tmp_path):
    path = tmp_path / "guards-seen.json"
    seen.write_record({**ALL_OFF, "removal": True}, path=path, now=5.0)

    def raises(on):
        raise RuntimeError("boom")
    runner = GuardRunner("codex", settings=lambda: ([], 3000), seen_path=path, load=raises)
    try:
        runner.reload()
        # No fact is written false by a failure: each keeps the record's value.
        assert runner.facts == {**ALL_OFF, "removal": True}
        assert runner.stand_in == ["removal"]
        assert [e.id for e in runner.entries] == [seen.STAND_IN_PREFIX + "removal"]
        assert runner.record_facts() is True
        assert {k: seen.read_record(path)[k] for k in seen.FACTS} == runner.facts
    finally:
        runner.close()


# -- the three guards: unwatched, and a judge that doesn't import ---------------------------

def unwatched_runner(*founds: Found, watched: bool, harness="claude") -> GuardRunner:
    runner = GuardRunner(harness, settings=lambda: ([], 3000), watched=watched,
                         load=lambda on: Loaded(on=tuple(On(f, ("list",)) for f in founds)),
                         record=lambda *a: None, clear=lambda k: None)
    runner.reload()
    return runner


def test_unwatched_the_three_guards_entries_carry_deny_and_others_keep_theirs():
    founds = (SHIPPED["removal"], SHIPPED["no-nested-agents"],
              ask_found(on_error="allow"), judged("mine", lambda c: None))
    for watched, want in ((True, "allow"), (False, "deny")):
        runner = unwatched_runner(*founds, watched=watched)
        try:
            by = {e.id: e.on_error for e in runner.entries}
            assert by["turns.removal"] == want and by["file:t.prompt"] == want
            assert by["turns.no-nested-agents"] == ("allow" if watched else "deny")
            assert by["t.mine"] == "allow"
        finally:
            runner.close()


@pytest.mark.parametrize("watched", [True, False])
def test_a_judge_of_the_three_that_doesnt_import_refuses_in_both_modes(watched):
    gone = Found("turns.removal", replace(SHIPPED["removal"].guard,
                                          judge="no_such_guard_module_x:fn"),
                 "module", module="turns")
    other = Found("t.other", Guard(name="other", calls={"claude": ("Bash",)},
                                   judge="no_such_guard_module_y:fn"), "module", module="t")
    runner = unwatched_runner(gone, other, watched=watched)
    try:
        call = ToolCall("claude", "s-1", None, "Bash", "tu-1", {"command": "cd t && rm *"})
        got = runner.ask(call, ["turns.removal", "t.other"])
        assert got.deny is not None and got.deny.startswith(
            break_deny("turns.removal", "its module did not load")[:-1])
        assert [b.denied for b in got.breaks] == [True, False]
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and len(runner._notes) < 2:
            time.sleep(0.01)
        notes = runner.take_notes()
        assert any(n.startswith("[turns] guard turns.removal could not load")
                   and n.endswith("are refused until it loads.") for n in notes)
        assert any(n.startswith("[turns] guard t.other could not load")
                   and n.endswith("run unchecked.") for n in notes)
    finally:
        runner.close()


def test_read_record_takes_only_a_whole_record(turns_env, tmp_path):
    from moxi_turns.guards import seen

    path = tmp_path / "r.json"
    assert seen.read_record(path) is None
    path.write_text("not json")
    assert seen.read_record(path) is None
    path.write_text('{"removal": true, "no_nested_agents": false}')
    assert seen.read_record(path) is None
    seen.write_record({"no_nested_agents": True}, path=path, now=5.0)
    assert seen.read_record(path) == {"at": 5.0, "removal": False,
                                      "no_nested_agents": True, "ask_step": False}
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".")]


# -- the headless endpoint ----------------------------------------------------------------

SHIPPED_ON = ("[guards]\nremoval = true\nno_nested_agents = true\n"
              "question_mode = true\n")


@pytest.fixture
def headless(turns_env):
    """The full endpoint of a session nobody attends (`--headless`)."""
    made = []

    def make(*, env=None, session="s-g"):
        rd, w = pipe_pair()
        harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work", watched=False)
        ep = Endpoint(harness, registry=Registry(), env=env)
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        assert harness.first_line()
        runner.wait_first()
        if session:
            runner.session(session)
            ep.open()
        made.append((ep, w))
        return ep, runner

    yield make
    for ep, w in made:
        ep.stop("the test ended")
        w.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_headless_endpoint_sends_the_unwatched_table_and_serves_as_any_session(
        turns_env, headless):
    from moxi_turns.guards import seen

    write_config(turns_env, SHIPPED_ON)
    _, runner = headless()
    first = runner.first
    assert first["op"] == leg.LINE_HELLO and first["leg"] == leg.LEG
    assert "prompt_wait_ms" in first and "floors" in first
    # Question mode is left out; the three guards' entries refuse when they can't check.
    assert [(e["id"], e["on_error"]) for e in first["guards"]] == [
        ("turns.removal", "deny"), ("turns.no-nested-agents", "deny")]
    assert first["guards_ok"] is True and first["stand_in"] == []
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == {
        "removal": True, "no_nested_agents": True, "ask_step": False}
    # A caller finds the session, and its Stop and context are served.
    assert moxi_turns.find(session_id="s-g") is not None
    answer = runner.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "cd /tmp/x && rm -rf *"}},
        "guards": ["turns.removal"]})
    assert answer["deny"]
    assert runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                          "session_id": "s-g"})["ok"] is True
    assert runner.post(leg.PATH_STOP, {"stop_hook_active": False})["ok"] is True


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_headless_endpoint_counts_each_reported_turn(turns_env, headless):
    from moxi_turns import run_limit

    run_limit._reset()
    env = {**os.environ, run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(0, 1)}
    _, runner = headless(env=env, session="s-limited")
    assert [entry["id"] for entry in runner.first["guards"]
            if entry["id"] == run_limit.GUARD_ID] == [run_limit.GUARD_ID]
    runner.turn_start("t1")
    body = {"call": {"tool": "Read"}, "guards": [run_limit.GUARD_ID]}
    assert runner.post(leg.PATH_GUARD, body).get("deny") is None
    assert runner.post(leg.PATH_GUARD, body)["deny"].startswith("run limit reached")
    runner.turn_complete("t1")
    runner.turn_start("t2")
    assert runner.post(leg.PATH_GUARD, body).get("deny") is None


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_the_full_endpoint_keeps_removals_own_on_error_and_question_mode(turns_env):
    write_config(turns_env, SHIPPED_ON)
    rd, w = pipe_pair()
    harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work")
    ep = Endpoint(harness, registry=Registry())
    try:
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        assert harness.first_line()
        runner.wait_first()
        by = {e["id"]: e["on_error"] for e in runner.first["guards"]}
        assert by == {"turns.removal": "allow", "turns.no-nested-agents": "allow",
                      "turns.question-mode": "deny"}
        assert runner.first["guards_ok"] is True and runner.first["stand_in"] == []
    finally:
        ep.stop("the test ended")
        w.close()


# -- the guards a session runs now -------------------------------------------------------

UNIX_LEG = pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
REMOVAL_ON = "[guards]\nremoval = true\nno_nested_agents = false\nquestion_mode = false\n"
BOTH_ON = "[guards]\nremoval = true\nno_nested_agents = true\nquestion_mode = false\n"


@pytest.fixture
def session_ep(turns_env):
    """The full endpoint of a Claude Code session on turns' config, `watched` or not."""
    made = []

    def make(*, watched=True):
        rd, w = pipe_pair()
        harness = ClaudeHarness(w, pid=os.getpid(), cwd="/work", watched=watched)
        ep = Endpoint(harness, registry=Registry())
        ep.prepare()
        harness.serve(str(ep.dir / protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        assert harness.first_line()
        runner.wait_first()
        runner.session("s-1")
        ep.open()
        made.append((ep, w))
        return ep, runner

    yield make
    for ep, w in made:
        ep.stop("the test ended")
        w.close()


def _ready_table(runner, source="startup"):
    """A ready, and the ids of the table its `guards` line handed over."""
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": source, "session_id": "s-1"})
    return [entry["id"] for entry in runner.tables.get(timeout=2)]


@UNIX_LEG
def test_the_first_lines_table_is_the_sessions_before_any_ready(turns_env, session_ep):
    write_config(turns_env, SHIPPED_ON)
    ep, runner = session_ep()
    ids = [entry["id"] for entry in runner.first["guards"]]
    assert ids == ["turns.removal", "turns.no-nested-agents", "turns.question-mode"]
    assert ep.session()["guards"] == ids
    assert moxi_turns.find(session_id="s-1").guards == frozenset(ids)


@UNIX_LEG
def test_a_guard_switched_on_after_the_last_ready_is_in_guards_after_the_next(
        turns_env, session_ep):
    write_config(turns_env, REMOVAL_ON)
    ep, runner = session_ep()
    s = moxi_turns.find(session_id="s-1")
    assert _ready_table(runner) == ["turns.removal"]
    write_config(turns_env, BOTH_ON)
    s.refresh()
    assert s.guards == {"turns.removal"}
    assert ep.session()["guards"] == ["turns.removal"]
    assert _ready_table(runner, "clear") == ["turns.removal", "turns.no-nested-agents"]
    s.refresh()
    assert s.guards == {"turns.removal", "turns.no-nested-agents"}


@UNIX_LEG
def test_a_guard_switched_off_stays_in_guards_until_the_next_ready(turns_env, session_ep):
    write_config(turns_env, BOTH_ON)
    ep, runner = session_ep()
    assert _ready_table(runner) == ["turns.removal", "turns.no-nested-agents"]
    write_config(turns_env, REMOVAL_ON)
    assert ep.session()["guards"] == ["turns.removal", "turns.no-nested-agents"]
    assert _ready_table(runner, "compact") == ["turns.removal"]
    assert ep.session()["guards"] == ["turns.removal"]


@UNIX_LEG
def test_a_table_whose_write_failed_changes_nothing(turns_env, session_ep, monkeypatch):
    write_config(turns_env, REMOVAL_ON)
    ep, runner = session_ep()
    assert ep.session()["guards"] == ["turns.removal"]
    write_config(turns_env, BOTH_ON)
    monkeypatch.setattr(ep.harness._lines, "write", lambda obj: False)
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear", "session_id": "s-1"})
    assert ep.session()["guards"] == ["turns.removal"]


@UNIX_LEG
def test_the_session_answer_loads_no_table(turns_env, session_ep, monkeypatch):
    write_config(turns_env, REMOVAL_ON)
    ep, _ = session_ep()
    write_config(turns_env, BOTH_ON)

    def no_reload():
        raise AssertionError("the session answer loaded a table")

    monkeypatch.setattr(ep.harness.guards, "reload", no_reload)
    assert ep.session()["guards"] == ["turns.removal"]
    assert moxi_turns.find(session_id="s-1").guards == {"turns.removal"}


@UNIX_LEG
def test_a_headless_sessions_guards_leave_question_mode_out(turns_env, session_ep):
    write_config(turns_env, SHIPPED_ON)
    ep, runner = session_ep(watched=False)
    assert ep.session()["guards"] == ["turns.removal", "turns.no-nested-agents"]
    assert _ready_table(runner) == ["turns.removal", "turns.no-nested-agents"]
    assert ep.session()["guards"] == ["turns.removal", "turns.no-nested-agents"]


@UNIX_LEG
def test_a_table_made_while_the_config_did_not_read_is_the_answer(turns_env, session_ep):
    write_config(turns_env, REMOVAL_ON)
    ep, runner = session_ep()
    assert ep.session()["guards"] == ["turns.removal"]
    write_config(turns_env, "[guards\n")
    runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "clear", "session_id": "s-1"})
    line = runner.guards_lines.get(timeout=2)
    assert line["guards_ok"] is False
    assert ep.session()["guards"] == [entry["id"] for entry in line["table"]]


@UNIX_LEG
def test_an_empty_table_is_an_empty_list(leg_rig):
    ep, runner, _ = leg_rig()
    assert runner.first["guards"] == []
    assert ep.session()["guards"] == []
    assert moxi_turns.find(session_id="s-1").guards == frozenset()


# -- a host's run's endpoint --------------------------------------------------------------


@pytest.fixture
def guards_only(turns_env):
    """The endpoint the runner spawns in a run of turns' Claude host."""
    from moxi_turns.claude_endpoint import GuardsOnly

    made = []

    def make(**kw):
        rd, w = pipe_pair()
        harness = GuardsOnly(w, cwd="/work", **kw)
        endpoint_dir = harness.make_dir()
        harness.serve(protocol.endpoint_socket(endpoint_dir, protocol.MOD_SOCK))
        runner = FakeRunner(rd)
        assert harness.first_line()
        runner.wait_first()
        made.append((harness, w))
        return harness, runner

    yield make
    for harness, w in made:
        harness.close()
        w.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_hosts_run_endpoint_serves_the_guards_and_adds_nothing_else(turns_env,
                                                                     guards_only):
    from moxi_turns.guards import seen

    write_config(turns_env, SHIPPED_ON)
    harness, runner = guards_only()
    first = runner.first
    assert set(first) == {"op", "leg", "mod_sock", "endpoint_version", "pid", "guards",
                          "guards_ok", "stand_in"}
    assert first["op"] == leg.LINE_HELLO and first["leg"] == leg.LEG
    # Question mode is left out; the three guards' entries refuse when they can't check.
    assert [(e["id"], e["on_error"]) for e in first["guards"]] == [
        ("turns.removal", "deny"), ("turns.no-nested-agents", "deny")]
    record = seen.read_record()
    assert {k: record[k] for k in seen.FACTS} == {
        "removal": True, "no_nested_agents": True, "ask_step": False}
    runner.session("s-g")
    assert moxi_turns.find(session_id="s-g") is None
    assert harness.session_id == "s-g"
    answer = runner.post(leg.PATH_GUARD, {
        "call": {"tool": "Bash", "input": {"command": "cd /tmp/x && rm -rf *"}},
        "guards": ["turns.removal"]})
    assert answer["deny"]
    # The runner of a run nobody attends asks every hook; each answer adds nothing.
    assert runner.post(leg.PATH_CONTEXT, {"event": "ready", "source": "startup",
                                          "session_id": "s-g", "wait_ms": 100}) == {
        "ok": True, "context": None}
    assert runner.post(leg.PATH_STOP, {"stop_hook_active": False}) == {
        "ok": True, "reason": None}
    assert runner.post(leg.PATH_AFTER_TOOL, {"call": {}, "rows": []}) == {
        "ok": True, "context": None}
    assert runner.post(leg.PATH_USAGE, {"usage": {}}) == {"ok": True}
    for path in (leg.PATH_GATE_ENTRY, leg.PATH_GATE_COMMAND):
        status, _ = post(runner.mod_sock, path, {})
        assert status == 400, path
    with pytest.raises(queue.Empty):
        runner.lines.get(timeout=0.2)


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_hosts_run_endpoint_counts_each_reported_turn(turns_env, guards_only):
    from moxi_turns import run_limit

    run_limit._reset()
    env = {**os.environ, run_limit.RUN_LIMIT_ENV: run_limit.run_limit_stamp(0, 1)}
    harness, runner = guards_only(env=env)
    assert [entry["id"] for entry in runner.first["guards"]
            if entry["id"] == run_limit.GUARD_ID] == [run_limit.GUARD_ID]
    runner.session("s-limited")
    runner.turn_start("t1")
    body = {"call": {"tool": "Read"}, "guards": [run_limit.GUARD_ID]}
    assert runner.post(leg.PATH_GUARD, body).get("deny") is None
    assert runner.post(leg.PATH_GUARD, body)["deny"]
    # Out-of-order and stale completions leave the open turn; its own closes it.
    runner.report(leg.R_TURN_START, seq=10, turn_id="t2")
    t2_start = harness.turn_started_at
    runner.report(leg.R_TURN_COMPLETE, seq=9, turn_id="t2")
    runner.report(leg.R_TURN_COMPLETE, seq=11, turn_id="t1")
    assert harness.turn_id == "t2" and harness.turn_started_at == t2_start
    runner.report(leg.R_TURN_COMPLETE, seq=12, turn_id="t2")
    assert harness.turn_id is None and harness.turn_started_at is None
    assert runner.post(leg.PATH_GUARD, body)["deny"] == run_limit.NO_TURN


@pytest.mark.skipif(sys.platform == "win32", reason="Windows: the Claude leg's mod.sock is a Unix socket, which Python can't serve there")
def test_a_hosts_run_endpoint_whose_config_doesnt_read_stands_in_by_the_record(
        turns_env, guards_only):
    from moxi_turns.guards import seen

    seen.write_record({"removal": True}, now=5.0)
    write_config(turns_env, "[guards\n")
    _, runner = guards_only()
    assert runner.first["guards"] == [] and runner.first["guards_ok"] is False
    assert runner.first["stand_in"] == ["removal"]
    assert seen.read_record()["at"] == 5.0


def test_hosted_reads_the_hosts_pid_as_the_runs_parent(tmp_path):
    import subprocess
    import sys

    from moxi_turns.claude_endpoint import hosted
    from moxi_turns.claude_host import CLAUDE_HOST_ENV

    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        mine = str(os.getpid())
        # The child stands in for a run's Claude Code, this process for its host.
        assert hosted({CLAUDE_HOST_ENV: mine}, child.pid) is True
        # A Claude Code whose parent is not the host named, or no stamp, or not a pid.
        assert hosted({CLAUDE_HOST_ENV: mine}, os.getpid()) is False
        assert hosted({}, child.pid) is False
        for stamp in ("", "0", "-1", "x", " 1"):
            assert hosted({CLAUDE_HOST_ENV: stamp}, child.pid) is False, stamp
    finally:
        child.kill()
        child.wait()


# -- the plain-shell check on Codex's table ------------------------------------------------

from moxi_turns.guards import WHO, plain_shell  # noqa: E402 - beside the check's tests

#: A guard of another module on every harness's shell tool.
OTHER_SHELL = Found("other.shell", Guard(
    name="shell", calls={"claude": ("Bash",), "codex": ("Bash",), "copilot": ("Bash",),
                         "opencode": ("bash",), "pi": ("bash",)},
    match={"command": "^git push"}, deny="no pushes"), "module", module="other")
STAR = Found("file:t.every", Guard(name="every", calls={"codex": ("*",)},
                                   match={"command": "^git push"}, deny="no pushes"),
             "toml", path="/g/t.toml")
SPAWNS = Found("other.spawns", Guard(name="spawns", calls={"codex": ("spawn_agent",)},
                                     deny="no spawns"), "module", module="other")


def plain_runner(tmp_path, *on: Found, stamp: str | None = "req-1", harness="codex",
                 problems=(), settings=None, load=None, max_wait=3000, **kwargs):
    env = {k: v for k, v in os.environ.items() if k != plain_shell.LAUNCHER_REQUEST_ENV}
    if stamp is not None:
        env[plain_shell.LAUNCHER_REQUEST_ENV] = stamp
    held = Loaded(on=tuple(On(f, ("list",)) for f in on), problems=tuple(problems))
    runner = GuardRunner(harness, env=env, settings=settings or (lambda: ([], max_wait)),
                         load=load or (lambda _on: held), seen_path=tmp_path / "seen.json",
                         **{"record": lambda *a: None, "clear": lambda k: None, **kwargs})
    runner.reload()
    return runner


def has_plain_check(runner) -> bool:
    return any(e.id == plain_shell.GUARD_ID for e in runner.entries)


def plain_call(command: str) -> ToolCall:
    return ToolCall("codex", "s-1", None, "Bash", input={"command": command})


def plain_judged(runner, command: str) -> Answer | None:
    got = decide(runner.entries, "Bash", None, {"command": command})
    if got.deny is not None:
        return Answer(deny=got.deny)
    return runner.ask(plain_call(command), got.ask) if got.ask else None


@pytest.mark.parametrize("on", [SHIPPED["removal"], OTHER_SHELL, STAR],
                         ids=["turns", "another module", "a pattern"])
def test_with_the_stamp_and_a_shell_guard_the_check_ends_the_table(tmp_path, on):
    runner = plain_runner(tmp_path, on)
    try:
        last = runner.entries[-1]
        assert last.id == plain_shell.GUARD_ID and last.calls == ("Bash",)
        assert last.who == WHO[0]          # a subagent's call too
        assert (last.judge, last.on_error, last.step) == (True, "allow", "call")
        assert last.deadline_ms == plain_shell.DEADLINE_MS and last.by == ("launcher",)
        assert plain_judged(runner, "bash").deny == plain_shell.REFUSAL
        assert plain_judged(runner, "ls") is None
        assert plain_judged(runner, "bash -c 'echo one'").deny is None
    finally:
        runner.close()


def test_the_checks_deadline_is_held_under_max_wait(tmp_path):
    runner = plain_runner(tmp_path, OTHER_SHELL, max_wait=300)
    try:
        assert runner.entries[-1].deadline_ms == 300
    finally:
        runner.close()


@pytest.mark.parametrize("on", [(), (SPAWNS,), (SHIPPED["no-nested-agents"],)])
def test_with_every_guard_read_and_none_on_shell_commands_there_is_no_check(tmp_path, on):
    runner = plain_runner(tmp_path, *on)
    try:
        assert not has_plain_check(runner)
        assert plain_judged(runner, "bash") is None
    finally:
        runner.close()


def _unreadable():
    raise ValueError("turns.toml does not parse")


def _raises(_on):
    raise RuntimeError("boom")


BAD_MATCH = Found("other.bad", Guard(name="bad", calls={"codex": ("spawn_agent",)},
                                     match={"message": "("}, deny="no"),
                  "module", module="other")
UNREAD = {
    "a config that doesn't read": {"settings": _unreadable},
    "a loader that raises": {"load": _raises},
    "a module whose guards fail to load": {"problems": (
        Problem("other", "load", "its guards do not load: ImportError: x"),)},
    "a custom file that doesn't load": {"problems": (
        Problem("/g/t.py", "load", "the file does not load: x", on=True),)},
    "a guard that is on with a wrong shape": {"problems": (
        Problem("other.x", "shape", "calls is wrong", on=True),)},
    "a guard that is on and missing": {"problems": (
        Problem("gone.guard", "missing", "guards.run names gone.guard, but ..."),)},
    "a switch problem": {"problems": (
        Problem("other.x", "switch", "switch other x reads off: bad"),)},
    "a sessions problem": {"problems": (
        Problem("other.x", "sessions", "sessions a.b:c reads off: bad"),)},
    "a match that doesn't compile": {"on": (BAD_MATCH,)},
}


@pytest.mark.parametrize("way", list(UNREAD))
def test_where_the_guards_were_not_all_read_the_check_is_there(tmp_path, way):
    given = dict(UNREAD[way])
    on = given.pop("on", ())
    plain = tmp_path / "plain"
    stamped = tmp_path / "stamped"
    plain.mkdir()
    stamped.mkdir()
    # No fact of the record stands in for a shell guard: the check is there by the rule.
    seen.write_record(ALL_OFF, path=plain / "seen.json", now=5.0)
    seen.write_record(ALL_OFF, path=stamped / "seen.json", now=5.0)
    without = plain_runner(plain, *on, stamp=None, **given)
    runner = plain_runner(stamped, *on, **given)
    try:
        assert not has_plain_check(without)
        assert runner.entries[-1].id == plain_shell.GUARD_ID
        assert [e.id for e in runner.entries[:-1]] == [e.id for e in without.entries]
        assert not any(e.names("Bash") for e in without.entries)
        assert runner.facts == without.facts and runner.stand_in == without.stand_in
        assert runner.record_facts() is without.record_facts()
        mine, theirs = seen.read_record(stamped / "seen.json"), seen.read_record(
            plain / "seen.json")
        assert {k: mine[k] for k in seen.FACTS} == {k: theirs[k] for k in seen.FACTS}
        assert plain_judged(runner, "bash").deny == plain_shell.REFUSAL
    finally:
        runner.close()
        without.close()


@pytest.mark.parametrize("stamp", [None, "", "  "])
@pytest.mark.parametrize("way", [*UNREAD, "a shell guard"])
def test_without_the_stamp_or_with_a_blank_one_there_is_no_check(tmp_path, stamp, way):
    given = dict(UNREAD.get(way, {}))
    on = given.pop("on", (SHIPPED["removal"],))
    runner = plain_runner(tmp_path, *on, stamp=stamp, **given)
    try:
        assert not has_plain_check(runner)
        assert plain_judged(runner, "bash") is None
    finally:
        runner.close()


def test_without_the_stamp_the_removal_guard_still_refuses_what_it_covers(tmp_path):
    runner = plain_runner(tmp_path, SHIPPED["removal"], stamp=None)
    try:
        assert plain_judged(runner, "cd build && rm -rf *").deny
    finally:
        runner.close()


@pytest.mark.parametrize("harness, kw", [("claude", {}), ("opencode", {}), ("pi", {}),
                                         ("copilot", {"acp_match": True,
                                                      "reads_name": True})])
def test_no_other_harness_has_the_check(tmp_path, harness, kw):
    for given in ({}, {"settings": _unreadable}):
        runner = plain_runner(tmp_path, OTHER_SHELL, harness=harness, **given, **kw)
        try:
            assert not has_plain_check(runner), given
        finally:
            runner.close()


def _judge_raises(call):
    raise RuntimeError("boom")


def _judge_hangs(call):
    time.sleep(0.5)


@pytest.mark.parametrize("watched", [True, False])
@pytest.mark.parametrize("target, why", [
    ("test_guard_run:_judge_raises", "it raised RuntimeError: boom"),
    ("test_guard_run:_judge_hangs", "it took longer than 50 ms"),
    ("no_such_module_for_the_plain_shell_check:judge", "its module did not load")])
def test_a_broken_check_lets_the_call_run_with_one_line_and_names_no_fix(
        tmp_path, monkeypatch, watched, target, why):
    monkeypatch.setattr(plain_shell, "JUDGE", target)
    records = []
    runner = plain_runner(tmp_path, OTHER_SHELL, watched=watched, max_wait=50,
                          record=lambda text, key, fix: records.append((text, key, fix)))
    try:
        assert runner.entries[-1].on_error == "allow"
        answer = runner.ask(plain_call("bash"), [plain_shell.GUARD_ID])
        assert answer.deny is None
        [line] = answer.broken
        assert line.startswith(f"[turns] guard {plain_shell.GUARD_ID} could not check "
                               f"this call ({why}")
        assert runner.flush()
        [(text, key, fix)] = records
        assert key == "guard:" + plain_shell.GUARD_ID and fix is None
    finally:
        runner.close()


# -- one tool with two names -------------------------------------------------------------

def _on(calls) -> On:
    return On(Found("t.g", Guard("g", calls, deny="no"), "py", path="/g/t.py"), ("list",))


@pytest.mark.parametrize(("named", "both"), [
    ("bash", ("bash", "shell")), ("shell", ("bash", "shell")),
    ("task", ("task", "subagent")), ("subagent", ("task", "subagent")),
    ("apply_patch", ("apply_patch", "patch")), ("patch", ("apply_patch", "patch"))])
def test_a_guard_on_one_name_of_an_opencode_tool_covers_it_under_both(named, both):
    entry = entry_for(_on({"opencode": (named,)}), "opencode", 3000)
    assert entry.calls == (named, *(n for n in both if n != named))
    assert entry.to_leg()["calls"] == list(entry.calls)
    for tool in both:
        assert decide([entry], tool, None, {}).deny == "no"
    assert decide([entry], "read", None, {}).verdict == "next"


@pytest.mark.parametrize(("patterns", "calls"), [
    (("sh*",), ("sh*", "bash")), (("*",), ("*",)), (("ba*", "shell"), ("ba*", "shell")),
    (("comms_send",), ("comms_send",))])
def test_a_pattern_adds_only_the_other_names_it_does_not_match(patterns, calls):
    assert entry_for(_on({"opencode": patterns}), "opencode", 3000).calls == calls


@pytest.mark.parametrize(("harness", "named"), [
    ("claude", "Bash"), ("codex", "Bash"), ("pi", "bash"), ("muse", "bash")])
def test_another_harness_keeps_the_names_a_guard_gives(harness, named):
    entry = entry_for(_on({harness: (named,), "opencode": ("read",)}), harness, 3000)
    assert entry.calls == (named,)
    assert decide([entry], "shell", None, {}).verdict == "next"


def test_the_shipped_guards_rows_on_opencode_are_their_own_patterns():
    from moxi_turns.guards import GUARDS

    for g in GUARDS:
        if g.patterns("opencode"):
            on = On(Found(f"turns.{g.name}", g, "module"), ("switch",))
            assert entry_for(on, "opencode", 3000).calls == g.patterns("opencode")


# -- log-only guards ---------------------------------------------------------------------

def _named(log_only: object, *, source: str = "module") -> Found:
    g = Guard(name="quiet", calls={"claude": ("Bash",)}, judge=":j")
    other = Guard(name="loud", calls={"claude": ("Bash",)}, judge=":j")
    space = SimpleNamespace(j=lambda c: None, GUARDS=(g, other), LOG_ONLY_BREAKS=log_only)
    if source == "module":
        return Found("m.quiet", g, "module", module="m", space=space)
    return Found("file:m.quiet", g, "py", path="/g/m.py", space=space)


@pytest.mark.parametrize("value, named", [
    (("quiet",), True),
    (["quiet", "loud"], True),
    (("loud",), False),
    ((), False),
    ("quiet", False),
    (("quiet", "gone"), False),
    (("quiet", 3), False),
    ({"quiet": True}, False),
    (None, False),
], ids=["tuple", "list", "other", "empty", "a-string", "a-stranger", "not-text", "dict",
        "absent"])
def test_log_only_reads_a_tuple_of_the_files_own_names(value, named):
    from moxi_turns.guards import is_log_only

    assert is_log_only(_named(value)) is named


def test_a_custom_file_is_never_read_for_log_only():
    from moxi_turns.guards import is_log_only

    found = _named(("quiet",), source="py")
    assert is_log_only(found) is False
    on = On(found, ("list",))
    assert entry_for(on, "claude", 3000).log_only is False


def test_the_leg_form_carries_log_only_and_reads_its_absence_as_false():
    on = On(_named(("quiet",)), ("list",))
    e = entry_for(on, "claude", 3000)
    leg_form = e.to_leg()
    assert leg_form["log_only"] is True
    assert Entry.of(e.id, leg_form).log_only is True
    without = {k: v for k, v in leg_form.items() if k != "log_only"}
    assert Entry.of(e.id, without).log_only is False
    assert Entry.of(e.id, {**without, "log_only": "yes"}).log_only is False
