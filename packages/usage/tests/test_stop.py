"""The stop: usage's guard for turns that holds a session past its stop mark to wrap-up,
its latch, its words and its declaration. Calls are turns' own `ToolCall` where turns'
answers matter and plain objects shaped like it elsewhere; the session's working
directory and handoff folder are real directories in the test's tmp."""

import importlib
import json
import logging
import os
import shlex
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi_dev.testing import PROC_WAIT_S
from moxi_sessions import api as sessions
from moxi_usage import mark, stop, thresholds

from conftest import write_config

SESSION = "0190b000-0000-7000-8000-0000000004d1"
#: The stop's own limit for a git asked for HEAD, which the `repo` fixture lengthens.
HEAD_READ_S = stop.HEAD_READ_S
AGENT = "a0190b00000004d1"
NOW = 1793400000.0

turns = modules.load("turns").api


@pytest.fixture(autouse=True)
def fresh():
    stop.reset()
    yield
    stop.reset()


@pytest.fixture()
def where(tmp_path):
    """The session's working directory and its handoff folder, real paths, and a home
    whose Claude folder holds an inline handoff skill."""
    root = os.path.realpath(tmp_path)
    work = os.path.join(root, "work", "project")
    handoffs = os.path.join(root, "handoffs")
    os.makedirs(work)
    os.makedirs(handoffs)
    home = os.path.join(root, "home")
    skill(os.path.join(home, ".claude"), "handoff")
    return SimpleNamespace(work=work, handoffs=handoffs, home=home, root=root)


def skill(base, name, *, context=None, command=False):
    """Write the skill `name` under `base` (a `.claude` folder or a plugin's), as
    `skills/<name>/SKILL.md` or, with `command`, the older `commands/<name>.md`; with
    `context`, its frontmatter sets it. Returns the file's path."""
    path = os.path.join(base, "commands", f"{name}.md") if command else \
        os.path.join(base, "skills", name, "SKILL.md")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    front = f"name: {name}\ndescription: a test skill\n"
    if context is not None:
        front += f"context: {context}\n"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"---\n{front}---\n\n# {name}\n\ncontext: fork is body text here.\n")
    return path


def stamps(where, mark="2.5x"):
    """The launch's stamps and its home; USERPROFILE too, the home Windows reads."""
    return {"MOXI_USAGE_STOP_AT": mark, "MOXI_USAGE_STOP_HANDOFFS": where.handoffs,
            "HOME": where.home, "USERPROFILE": where.home}


def fill(tool, tool_input, **paths):
    """`tool_input` with `{name}` filled from `paths`; in a Bash command each path is
    spelled with `/`, as a Bash command on Windows writes one (the reader refuses a
    backslash outside quotes; on Linux and macOS this changes nothing)."""
    if tool == "Bash":
        paths = {k: v.replace("\\", "/") for k, v in paths.items()}
    return {k: v.format(**paths) if isinstance(v, str) else v for k, v in tool_input.items()}


def call(where, tool="Grep", tool_input=None, *, agent_id=None, env=None,
         record_path=None, turns_call=False):
    fields = dict(harness="claude", session_id=SESSION, agent_id=agent_id, tool=tool,
                  tool_use_id="toolu_1", input=tool_input or {}, cwd=where.work,
                  record_path=record_path, env=stamps(where) if env is None else env)
    if turns_call:
        return turns.ToolCall(**fields)
    return SimpleNamespace(**fields, prompts=())


def bash(where, command, **kwargs):
    return call(where, "Bash", {"command": command}, **kwargs)


def latch(*, purpose=stop.RELAUNCH):
    assert stop.latch("claude", SESSION, mark="2.5x", tokens=400_000, threshold=399_000,
                      model="claude-opus-5-5", at=NOW, purpose=purpose)


def queue_stamps(where):
    handoff = os.path.join(where.root, "state", "queue", "job-1", "1.md")
    os.makedirs(os.path.dirname(handoff), exist_ok=True)
    return {"MOXI_USAGE_STOP_AT": "1.5x", "MOXI_USAGE_STOP_HANDOFF": handoff,
            "MOXI_USAGE_STOP_WAY_OUT": "queue", "HOME": where.home}


def skill_call(where, name, **kwargs):
    return call(where, "Skill", {"skill": name}, **kwargs)


#: The stop text the test's launch reads, before the reason in brackets.
def stopped(where):
    return (f"This session is past its stop mark (2.5x). Only wrap-up works now: commit "
            f"your work with git, write your handoff in {where.handoffs}, send what you "
            "owe on comms, then run moxi launcher relaunch --self --handoff FILE.")


# --- the declaration --------------------------------------------------------------------

def loader():
    """turns' guard loader, which turns' own endpoint runs."""
    return importlib.import_module("moxi_turns.guards")


def test_the_guard_is_declared_as_turns_reads_it():
    from moxi_usage.guards import GUARDS

    g = next(g for g in GUARDS if g.name == "stop")
    assert isinstance(g, turns.Guard)
    assert (g.who, g.judge, g.switch, g.sessions, g.on_error) == (
        "main", "moxi_usage.stop:judge", None, "moxi_usage.stop:on_for", "allow")
    assert g.calls == {"claude": ("*",), "codex": ("*",), "opencode": ("*",)}
    assert g.problems() == []


def test_it_runs_only_in_a_session_whose_launch_stamped_a_stop_mark(where):
    assert stop.on_for({"MOXI_USAGE_STOP_AT": "2.5x"}) is True
    assert stop.on_for({"MOXI_USAGE_STOP_AT": ""}) is False
    assert stop.on_for({}) is False
    on = loader().load(on=[], env=stamps(where)).get("usage.stop")
    assert on is not None and on.by == ("sessions",)
    got = loader().load(on=[], env={})
    assert got.get("usage.stop") is None
    assert "usage.stop" in [f.id for f in got.off]
    assert not [p for p in got.problems if p.id.startswith("usage")]


# --- before the latch -------------------------------------------------------------------

def blank(harness="claude"):
    """The session's record, holding a prompt and no request yet; its path."""
    if harness == "codex":
        rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")),
                                                thread_id=SESSION)
        rollout.user("go")
        rollout.write()
        return str(rollout.path)
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
    transcript.user("go")
    transcript.flush()
    return str(transcript.path)


@pytest.mark.parametrize("tool,tool_input", [
    ("Grep", {"pattern": "x"}), ("Bash", {"command": "pytest -q"}),
    ("Write", {"file_path": "/elsewhere/a.py", "content": "x"}), ("Agent", {}),
])
def test_with_no_latch_every_call_runs(where, tool, tool_input):
    record = blank()
    assert stop.decide(call(where, tool, tool_input, record_path=record)) is None
    assert stop.judge(call(where, tool, tool_input, record_path=record,
                           turns_call=True)) is None


def marked_record(*, compact_at=None, request_at=None):
    """A Claude record with a 100k table window and a settled restart point."""
    model = "claude-small-window"
    write_config(f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 100000
''')
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
    for _ in range(4):
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=20_000, cache_read=20_000, cache_write=0), model=model)
    if compact_at is not None:
        transcript.compaction(pre_tokens=compact_at)
    if request_at is not None:
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=request_at - 1_000, cache_read=1_000, cache_write=0), model=model)
    transcript.flush()
    return transcript


def warn_at():
    return __import__("math").ceil(thresholds.mark_exact(
        40_000, 20_000, thresholds.STARTING_GROWTH_TOKENS, 1.0, 0.05, "1x"))


def test_the_guard_reads_a_hard_request_before_it_judges_the_next_call(where):
    transcript = marked_record(request_at=90_000)
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert reason is not None and reason.startswith("This session is past its stop mark")
    assert stop.latched("claude", SESSION)["threshold"] == 90_000


def test_the_guard_reads_a_compaction_past_the_warn_mark_without_a_listener(where):
    transcript = marked_record(compact_at=warn_at())
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert reason is not None
    assert stop.latched("claude", SESSION)["mark"] == "1x"


def test_a_batch_reads_the_model_table_once_and_a_new_window_counts_at_the_next_call(
        where, monkeypatch):
    from moxi_usage import models

    transcript = marked_record(request_at=55_000)          # under 1.5x
    reads, real = [], models.table
    monkeypatch.setattr(models, "table", lambda env=None: reads.append(1) or real(env))
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    made = call(where, env=env, record_path=str(transcript.path))
    assert stop.decide(made) is None
    assert len(reads) == 1                                 # five requests, one table
    small = Path(settings_file()).read_text(encoding="utf-8").replace("100000", "50000")
    write_config(small)
    transcript.user("go")
    transcript.assistant("ok", usage=sessions.testing.usage(
        input_tokens=54_000, cache_read=1_000, cache_write=0), model="claude-small-window")
    transcript.flush()
    assert stop.decide(made) is not None                   # the same process
    assert stop.latched("claude", SESSION)["threshold"] == 45_000


def test_a_percent_mark_is_worked_out_from_the_table_it_is_given():
    from moxi_usage import models

    write_config('[[model]]\nid = "claude-small-window"\nwindow = 100000\n')
    given = models.table()
    write_config('[[model]]\nid = "claude-small-window"\nwindow = 50000\n')
    fold = thresholds.Fold()
    fold.add(thresholds.Call(9_000, cache_read=10, write_5m=0, write_1h=0,
                             model="claude-small-window"))
    for table, want in ((given, 60_000), (None, 30_000)):
        point = thresholds.point(fold, table=table, marks=("60%",))
        mark.bound_thresholds(point, hard_mark=None, reported_window=None, table=table)
        assert point.marks["60%"].tokens == want


def settings_file():
    from moxi.paths import Layout

    return Layout("usage").config_file()


def test_a_compaction_under_the_warn_mark_latches_nothing(where):
    transcript = marked_record(compact_at=1)
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    assert stop.decide(call(where, env=env, record_path=str(transcript.path))) is None
    assert stop.latched("claude", SESSION) is None


# --- estimated marks --------------------------------------------------------------------
# A model the table can't price is stopped at an estimate: NEWER borrows OLDER's ratios,
# NOBODY takes the standing ones and the assumed window, which never caps the stop.

UPDATE = "for the real numbers run moxi usage prices update"
OLDER, NEWER, NOBODY = "claude-quill-3-1", "claude-quill-3-2", "claude-nobody-9"
QUILL = f"""[[model]]
id = "{OLDER}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 1000000
"""
SAID = {NEWER: f"estimated from {OLDER}; {UPDATE}",
        NOBODY: f"estimated from standing ratios; {UPDATE}"}


@pytest.fixture()
def steady(monkeypatch):
    """g stays the starting growth, so a big request doesn't move the mark it crosses."""
    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)


def estimated_at(model, mark_name, *, hard, settled_calls=4, settled_at=40_000,
                 read=20_000):
    """The least context of the request after `settled_calls` at `settled_at` that is at
    or past `model`'s estimated mark, as the guard reads it after that request."""
    fold = thresholds.Fold()
    for _ in range(settled_calls):
        fold.add(thresholds.Call(settled_at, cache_read=read, write_5m=0, write_1h=0,
                                 model=model))

    def limit(state):
        point = thresholds.point(state, marks=(mark_name,))
        mark.bound_thresholds(point, hard_mark=mark_name if hard else None,
                              reported_window=None)
        return point.marks[mark_name].tokens

    candidate = limit(fold)
    for _ in range(20):
        future = fold.copy()
        future.add(thresholds.Call(candidate, cache_read=1_000, write_5m=0, write_1h=0,
                                   model=model))
        found = limit(future)
        if candidate >= found:
            return candidate
        candidate = found
    raise AssertionError(f"the estimated {mark_name} mark did not settle")


def estimated_record(model, *, request_at=None, compact_at=None):
    write_config(QUILL)
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
    for _ in range(4):
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=20_000, cache_read=20_000, cache_write=0), model=model)
    if compact_at is not None:
        transcript.compaction(pre_tokens=compact_at)
    if request_at is not None:
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=request_at - 1_000, cache_read=1_000, cache_write=0), model=model)
    transcript.flush()
    return transcript


@pytest.mark.parametrize("model,mark_name", [(NEWER, "1.5x"), (NOBODY, "5x")])
@pytest.mark.parametrize("below", [True, False])
def test_the_guard_stops_at_an_estimated_mark_and_says_so(where, steady, model, mark_name,
                                                           below):
    write_config(QUILL)
    at = estimated_at(model, mark_name, hard=True)
    if model == NOBODY:
        assert at > 180_000                      # the assumed window never caps the stop
    transcript = estimated_record(model, request_at=at - 1 if below else at)
    env = stamps(where, mark_name)
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    if below:
        assert reason is None and stop.latched("claude", SESSION) is None
        return
    sentence = f"The mark for {model} is {SAID[model]}."
    assert reason.startswith(f"{stop.stop_text(env)} {sentence} (")
    held = json.loads(stop.latch_file("claude", SESSION).read_text())
    assert held["estimate"] == {"model": model, "from": OLDER if model == NEWER else None}
    assert held["threshold"] == at
    assert stop.decide(call(where, env=env, record_path=str(transcript.path))) == reason
    stop.reset()                                 # a fresh process reads the latch
    assert stop.decide(call(where, env=env, record_path=str(transcript.path))) == reason


def test_a_refusal_after_the_models_row_came_in_says_only_what_the_mark_rested_on(where):
    write_config(QUILL)
    at = estimated_at(NEWER, "1.5x", hard=True)
    transcript = estimated_record(NEWER, request_at=at)
    env = stamps(where, "1.5x")
    assert stop.decide(call(where, env=env, record_path=str(transcript.path))) is not None
    write_config(QUILL + "\n" + QUILL.replace(OLDER, NEWER))
    stop.reset()
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert reason.startswith(f"{stop.stop_text(env)} The mark for {NEWER} is estimated "
                             f"from {OLDER}. (")


def test_a_compaction_past_an_estimated_warn_mark_latches_and_says_so(where, steady):
    write_config(QUILL)
    warn = estimated_at(NEWER, "1x", hard=False, settled_calls=3)
    transcript = estimated_record(NEWER, compact_at=warn)
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert f"The mark for {NEWER} is {SAID[NEWER]}." in reason
    held = stop.latched("claude", SESSION)
    assert (held["mark"], held["estimate"]) == ("1x", {"model": NEWER, "from": OLDER})


def test_a_queue_stops_fixed_text_gets_the_sentence_too(where):
    assert stop.latch("claude", SESSION, mark="1.5x", tokens=400_000, threshold=399_000,
                      model=NOBODY, at=NOW, purpose=stop.QUEUE,
                      estimate={"model": NOBODY, "from": None})
    env = queue_stamps(where)
    reason = stop.decide(call(where, env=env))
    assert reason.startswith(f"{stop.stop_text(env)} The mark for {NOBODY} is "
                             f"{SAID[NOBODY]}. (")


def test_stop_state_reads_the_estimated_warn_mark_as_the_notice_does(where, steady):
    write_config(QUILL)
    transcript = estimated_record(NOBODY, request_at=170_000)
    found = stop.stop_state(SESSION, harness="claude", stamps={"MOXI_USAGE_WARN_AT": "2x"},
                            record_path=str(transcript.path))
    assert found.threshold == min(estimated_at(NOBODY, "2x", hard=False), 180_000)
    assert found.reason is None and found.past_mark is (170_000 >= found.threshold)


def test_the_guard_reads_a_codex_compacted_line_at_the_newest_request(where):
    model = "codex-small-window"
    write_config(f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 200000
''')
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")),
                                            thread_id=SESSION)
    rollout.turn(model, context_window=200_000)
    compacted_at = 120_000
    for tokens in (*((40_000,) * 4), *((compacted_at,) * 10)):
        rollout.user("go")
        rollout.request(sessions.testing.token_usage(
            input_tokens=tokens, cached=20_000), context_window=200_000)
    rollout.compaction("compacted")
    rollout.flush()
    env = {**stamps(where, "2x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(codex_call(where, "Bash", {"command": "pytest -q"}, env=env,
                                    record_path=str(rollout.path)))
    assert reason is not None and reason.startswith("This session is past its stop mark")
    held = stop.latched("codex", SESSION)
    assert (held["mark"], held["tokens"]) == ("1x", compacted_at)


def test_a_queue_stop_the_guard_reads_is_latched_for_the_queue(where):
    transcript = marked_record(request_at=90_000)
    env = {**queue_stamps(where), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert reason is not None and reason.startswith("This queue run is past its stop mark")
    held = stop.latched("claude", SESSION)
    assert (held["purpose"], held["threshold"]) == (stop.QUEUE, 90_000)


def forked_record(*, parent_peak, carried):
    """A Claude fork's record: the parent's four settled requests and its `parent_peak`
    request, marked `forkedFrom` when `carried`, then four of the child's own requests."""
    model = "claude-small-window"
    write_config(f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 100000
''')
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
    fork = {"forkedFrom": {"sessionId": "parent", "messageUuid": "message"}}

    def request(tokens, *, from_parent):
        transcript.user("go")
        made = transcript.request(usage_block=sessions.testing.usage(
            input_tokens=tokens - 1_000, cache_read=1_000, cache_write=0), model=model)
        made.text("ok", **(fork if from_parent and carried else {}))

    for tokens in (40_000, 40_000, 40_000, 40_000, parent_peak):
        request(tokens, from_parent=True)
    for _ in range(4):
        request(40_000, from_parent=False)
    transcript.flush()
    return transcript


@pytest.mark.parametrize("carried,latches", [(True, False), (False, True)])
def test_a_forks_carried_parent_requests_do_not_latch_the_stop(where, carried, latches):
    transcript = forked_record(parent_peak=95_000, carried=carried)
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(call(where, env=env, record_path=str(transcript.path)))
    assert (reason is not None) is latches
    assert (stop.latched("claude", SESSION) is not None) is latches


def pi_forked_record(root, *, parent_peak, forked):
    """A Pi session at `SESSION`: its parent's four settled requests and its
    `parent_peak` request, then four of its own. With `forked` the session is a fork, so
    the parent's five are its carried copy; else they are its own."""
    model = "claude-small-window"
    write_config(f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 100000
''')
    testing = sessions.testing

    def request(session, tokens):
        session.user("go")
        session.assistant("ok", model=model, usage=testing.pi_usage(
            fresh=tokens - 1_000, cache_read=1_000))

    first = testing.PiSession(root, session_id="pi-parent" if forked else SESSION)
    for tokens in (40_000, 40_000, 40_000, 40_000, parent_peak):
        request(first, tokens)
    first.write()
    session = (testing.fork(first, session_id=SESSION, at=first.tick(60)) if forked
               else first)
    for _ in range(4):
        request(session, 40_000)
    session.write()
    return session


@pytest.mark.parametrize("forked,past", [(True, False), (False, True)])
def test_a_pi_forks_carried_parent_requests_do_not_pass_the_stop_mark(
        where, forked, past):
    session = pi_forked_record(Path(where.root) / "pi", parent_peak=95_000, forked=forked)
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    pi_call = SimpleNamespace(**{**vars(call(where, env=env, record_path=str(session.path))),
                                 "harness": "pi"})
    assert (stop._read_cause(pi_call, "1.5x", env, None) is not None) is past
    state = stop.stop_state(SESSION, harness="pi", stamps=env,
                            record_path=str(session.path))
    assert state.past_mark is past


def test_a_session_with_no_stop_mark_never_reads_its_record(where, monkeypatch):
    monkeypatch.setattr(sessions, "records_since",
                        lambda *args, **kwargs: pytest.fail("record read"))
    assert stop.decide(call(where, env={}, record_path="/not/read")) is None


# --- latched ----------------------------------------------------------------------------

@pytest.mark.parametrize("tool,tool_input", [
    ("Write", {"file_path": "{handoffs}/handoff.md", "content": "done, left, where"}),
    ("Edit", {"file_path": "{handoffs}/handoff.md", "old_string": "a", "new_string": "b"}),
    ("Read", {"file_path": "{handoffs}/handoff.md", "limit": 50}),
    ("Bash", {"command": "git status --short"}),
    ("Bash", {"command": "git add -A"}),
    ("Bash", {"command": "git commit -m 'wrap up'"}),
    ("Bash", {"command": "moxi repo rules"}),
    ("Bash", {"command": "moxi launcher handoff dir"}),
    ("Bash", {"command": "moxi launcher relaunch --self --handoff {handoffs}/handoff.md"}),
    ("Bash", {"command": "moxi comms send fleet-lead 'done; costs $5' --posture none"}),
    ("Bash", {"command": "moxi comms reply 4611686018427396090 \"on it\""}),
    ("Bash", {"command": "moxi comms whoami"}),
    ("mcp__comms__send", {"to": "fleet-lead", "text": "done"}),
    ("mcp__comms__history", {}),
    ("Skill", {"skill": "handoff"}),
    ("ToolSearch", {"query": "select:mcp__comms__send", "max_results": 1}),
    ("ToolSearch", {"query": "notebook jupyter", "max_results": 5}),
])
def test_latched_only_wrap_up_runs(where, tool, tool_input):
    latch()
    filled = fill(tool, tool_input, handoffs=where.handoffs)
    assert stop.decide(call(where, tool, filled)) is None


def test_queue_mode_uses_the_run_dir_words_and_no_self_relaunch(where):
    env = queue_stamps(where)
    handoff = env["MOXI_USAGE_STOP_HANDOFF"]
    latch(purpose=stop.QUEUE)
    text = stop.stop_text(env)
    assert text == ("This queue run is past its stop mark (1.5x). Only wrap-up works "
                    "now: finish allowed wrap-up, commit when the slice rule permits "
                    f"it, write the queue hand-off at {handoff}, send what you owe on "
                    "comms, then return. The queue starts a fresh run for work that "
                    "remains.")
    assert stop.handoff_roots(env) == (os.path.dirname(handoff),)
    assert stop.decide(call(where, "Write", {"file_path": handoff, "content": "state: left"},
                            env=env)) is None
    assert stop.decide(call(where, "Write", {
        "file_path": os.path.join(os.path.dirname(handoff), "notes.md"), "content": "done"},
        env=env)) is None
    assert stop.decide(bash(where, "moxi repo rules", env=env)) is None
    bash_handoff = handoff.replace("\\", "/")
    for command in ("moxi launcher handoff dir",
                    f"moxi launcher relaunch --self --handoff {bash_handoff}"):
        reason = stop.decide(bash(where, command, env=env))
        assert reason.startswith("This queue run is past its stop mark (1.5x).")
        assert reason.endswith("(moxi is not a wrap-up command)")


def test_queue_mode_with_no_valid_file_allows_no_markdown_write(where):
    env = {"MOXI_USAGE_STOP_AT": "1.5x", "MOXI_USAGE_STOP_HANDOFF": "relative.md",
           "MOXI_USAGE_STOP_WAY_OUT": "queue", "HOME": where.home}
    latch(purpose=stop.QUEUE)
    assert stop.handoff_roots(env) == ()
    path = os.path.join(where.handoffs, "left.md")
    reason = stop.decide(call(where, "Write", {
        "file_path": path, "content": "state: left"}, env=env))
    assert repr(path) in reason and "the hand-off roots []" in reason


@pytest.mark.parametrize("tool,tool_input,why", [
    ("Grep", {"pattern": "x"}, "Grep is not a wrap-up operation"),
    ("Agent", {"prompt": "go on"}, "Agent is not a wrap-up operation"),
    ("Bash", {"command": "pytest -q"}, "pytest is not a wrap-up command"),
    ("Bash", {"command": "git push"}, "wrap-up git takes status, diff, add [--] <path>"),
    ("Write", {"file_path": "{work}/a.md", "content": "x"},
     "is outside the hand-off roots"),
    ("Write", {"file_path": "{handoffs}/a.py", "content": "x"},
     "a hand-off file must end in .md"),
    ("Read", {"file_path": "{handoffs}/handoff.md"},
     "a hand-off Read needs a limit from 1 to 200"),
    ("Bash", {"command": "moxi launcher relaunch --self --handoff {work}/h.md"},
     "moxi is not a wrap-up command"),
    ("Bash", {"command": "moxi launcher relaunch --self"}, "moxi is not a wrap-up command"),
    ("Bash", {"command": "moxi comms send fleet-lead \"$(cat notes.md)\""},
     "'$' outside single quotes"),
    ("Bash", {"command": "cd {work} && moxi comms send fleet-lead done"},
     "moxi is not a wrap-up command"),
    ("Bash", {"command": "moxi comms exit-session x"}, "moxi is not a wrap-up command"),
    ("mcp__notes__search", {}, "mcp__notes__search is not a wrap-up operation"),
])
def test_latched_everything_else_is_refused_with_the_stop_text(where, tool, tool_input, why):
    latch()
    filled = fill(tool, tool_input, handoffs=where.handoffs, work=where.work)
    reason = stop.decide(call(where, tool, filled))
    assert reason.startswith(f"{stopped(where)} (") and why in reason
    if tool == "Write" and "outside" in why:
        assert repr(filled["file_path"]) in reason and repr(where.handoffs) in reason
    denied = stop.judge(call(where, tool, filled, turns_call=True))
    assert isinstance(denied, turns.Deny) and denied.reason == reason


def test_a_tool_toolsearch_loads_is_still_judged_when_called(where):
    latch()
    assert stop.decide(call(where, "ToolSearch", {"query": "select:NotebookEdit,WebFetch",
                                                  "max_results": 2})) is None
    for tool in ("NotebookEdit", "WebFetch"):
        reason = stop.decide(call(where, tool, {}))
        assert reason.endswith(f"({tool} is not a wrap-up operation)")
        assert isinstance(stop.judge(call(where, tool, {}, turns_call=True)), turns.Deny)


# --- skills past the stop --------------------------------------------------------------

def test_a_skill_that_runs_inline_loads(where):
    latch()
    assert stop.decide(skill_call(where, "handoff")) is None
    assert stop.decide(skill_call(where, "/handoff")) is None
    assert stop.judge(skill_call(where, "handoff", turns_call=True)) is None


@pytest.mark.parametrize("context", ["fork", "'fork'", '"Fork"', "fork  # in a subagent"])
def test_a_skill_that_runs_forked_is_refused_with_the_stop_text(where, context):
    skill(os.path.join(where.home, ".claude"), "survey", context=context)
    latch()
    reason = stop.decide(skill_call(where, "survey"))
    assert reason == f"{stopped(where)} (skill survey runs forked in a subagent)"
    denied = stop.judge(skill_call(where, "survey", turns_call=True))
    assert isinstance(denied, turns.Deny) and denied.reason == reason


def test_a_context_other_than_fork_and_body_text_load_inline(where):
    skill(os.path.join(where.home, ".claude"), "plain", context="inline")
    latch()
    # The fixture's body holds "context: fork" below the frontmatter: not read.
    assert stop.decide(skill_call(where, "plain")) is None


def test_a_skill_with_no_file_found_is_refused(where):
    latch()
    reason = stop.decide(skill_call(where, "simplify"))
    assert reason == (f"{stopped(where)} (no file of skill simplify is found, so whether "
                      "it runs in a subagent can't be told)")


@pytest.mark.parametrize("tool_input", [{}, {"skill": ""}, {"skill": "../handoff"},
                                        {"skill": "a/b"}, {"skill": 3}, {"skill": "a::b"}])
def test_a_skill_call_naming_no_skill_is_refused(where, tool_input):
    latch()
    reason = stop.decide(call(where, "Skill", tool_input))
    assert reason.endswith("(Skill names no skill a file can be found for)")


def test_project_skills_are_found_up_to_the_repositorys_root(where):
    repo = os.path.dirname(where.work)
    os.makedirs(os.path.join(repo, ".git"))
    skill(os.path.join(where.work, ".claude"), "here")
    skill(os.path.join(repo, ".claude"), "above", context="fork")
    skill(os.path.join(where.root, ".claude"), "outside")
    latch()
    assert stop.decide(skill_call(where, "here")) is None
    assert stop.decide(skill_call(where, "above")).endswith("runs forked in a subagent)")
    assert "no file of skill outside is found" in stop.decide(skill_call(where, "outside"))


def test_a_fork_anywhere_its_name_is_found_refuses(where):
    skill(os.path.join(where.work, ".claude"), "handoff", context="fork")
    latch()
    assert stop.decide(skill_call(where, "handoff")).endswith(
        "(skill handoff runs forked in a subagent)")


def test_an_older_command_file_is_read_too(where):
    skill(os.path.join(where.home, ".claude"), "deploy", context="fork", command=True)
    skill(os.path.join(where.work, ".claude"), "notes", command=True)
    latch()
    assert stop.decide(skill_call(where, "deploy")).endswith("runs forked in a subagent)")
    assert stop.decide(skill_call(where, "notes")) is None


def test_plugin_skills_are_found_through_claudes_plugin_list(where):
    claude_dir = os.path.join(where.home, ".claude")
    plugin = os.path.join(where.root, "plugins", "kit", "1.0.0")
    skill(plugin, "tidy")
    skill(plugin, "audit", context="fork")
    os.makedirs(os.path.join(claude_dir, "plugins"), exist_ok=True)
    with open(os.path.join(claude_dir, "plugins", "installed_plugins.json"), "w") as fh:
        json.dump({"version": 2, "plugins": {"kit@market": [
            {"scope": "user", "installPath": plugin}]}}, fh)
    latch()
    assert stop.decide(skill_call(where, "kit:tidy")) is None
    assert stop.decide(skill_call(where, "kit:audit")).endswith(
        "(skill kit:audit runs forked in a subagent)")
    assert "no file of skill other:tidy" in stop.decide(skill_call(where, "other:tidy"))


def test_a_plugin_skill_is_looked_for_only_in_its_plugin(where):
    claude_dir = os.path.join(where.home, ".claude")
    for base in (claude_dir, os.path.join(where.work, ".claude")):
        skill(base, "b")
        skill(base, "audit")
        skill(base, "deploy", command=True)
    bucket = os.path.join(claude_dir, "skills", "synced", "bucket-1")
    os.makedirs(os.path.join(bucket, "b"))
    with open(os.path.join(bucket, "b", "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write("---\nname: b\n---\n")
    plugin = os.path.join(where.root, "plugins", "kit", "1.0.0")
    skill(plugin, "audit", context="fork")
    os.makedirs(os.path.join(claude_dir, "plugins"), exist_ok=True)
    with open(os.path.join(claude_dir, "plugins", "installed_plugins.json"), "w") as fh:
        json.dump({"version": 2, "plugins": {"kit@market": [
            {"scope": "user", "installPath": plugin}]}}, fh)
    latch()
    assert stop.decide(skill_call(where, "b")) is None
    for name in ("a:b", "kit:b", "a:deploy", "kit:a:b"):
        assert stop.decide(skill_call(where, name)).endswith(
            f"(no file of skill {name} is found, so whether it runs in a subagent "
            "can't be told)")
    assert stop.decide(skill_call(where, "kit:audit")).endswith(
        "(skill kit:audit runs forked in a subagent)")


def test_synced_account_skills_are_found(where):
    bucket = os.path.join(where.home, ".claude", "skills", "synced", "bucket-1")
    os.makedirs(os.path.join(bucket, "docs"))
    with open(os.path.join(bucket, "docs", "SKILL.md"), "w", encoding="utf-8") as fh:
        fh.write("---\nname: docs\n---\n")
    latch()
    assert stop.decide(skill_call(where, "docs")) is None
    assert "no file of skill account-skills:docs is found" in stop.decide(
        skill_call(where, "account-skills:docs"))


def test_claudes_config_dir_is_the_sessions(where):
    config_dir = os.path.join(where.root, "claude-config")
    skill(config_dir, "wrap")
    latch()
    env = {**stamps(where), "CLAUDE_CONFIG_DIR": config_dir}
    assert stop.decide(skill_call(where, "wrap", env=env)) is None
    assert stop.decide(skill_call(where, "wrap")).endswith("can't be told)")


def test_an_unreadable_skill_file_is_refused(where):
    path = skill(os.path.join(where.home, ".claude"), "broken")
    with open(path, "wb") as fh:
        fh.write(b"---\ncontext: \xff\xfe\n---\n")
    latch()
    assert stop.decide(skill_call(where, "broken")).endswith(f"{path} can't be read)")


def test_a_subagents_calls_are_not_the_stops(where):
    latch()
    assert stop.decide(call(where, "Grep", {"pattern": "x"}, agent_id=AGENT)) is None


def test_a_launch_that_stamped_no_handoffs_may_write_no_notes(where):
    latch()
    env = {"MOXI_USAGE_STOP_AT": "2.5x", "HOME": where.home, "USERPROFILE": where.home}
    reason = stop.decide(call(where, "Write", {"file_path": f"{where.handoffs}/h.md",
                                               "content": "x"}, env=env))
    assert reason.startswith("This session is past its stop mark (2.5x)")
    assert f"write your handoff in {stop.NO_HANDOFF_DIR}," in reason
    assert repr(f"{where.handoffs}/h.md") in reason and "the hand-off roots []" in reason


def test_the_words_are_the_users_setting(where):
    write_config('[stop]\ndeny_text = "Stopped at {mark}; notes go in {folder}."\n')
    latch()
    assert stop.decide(bash(where, "ls")) == (
        f"Stopped at 2.5x; notes go in {where.handoffs}. (ls is not a wrap-up command)")
    write_config('[stop]\ndeny_text = "Stopped {at {mark}"\n')
    assert stop.decide(bash(where, "ls")) == "Stopped {at {mark} (ls is not a wrap-up command)"


def test_an_unreadable_config_keeps_the_shipped_words(where, caplog):
    write_config("[stop\n")
    latch()
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert stop.decide(bash(where, "ls")).startswith(
            "This session is past its stop mark (2.5x).")
        stop.decide(bash(where, "ls"))
    assert [r.message for r in caplog.records] == [
        "usage's config could not be read; the stop uses its shipped words"]


# --- the latch --------------------------------------------------------------------------

def test_the_latch_is_written_once_and_held_after_it_is_found(where):
    path = stop.latch_file("claude", SESSION)
    assert stop.latched("claude", SESSION) is None
    latch()
    doc = json.loads(path.read_text())
    assert (doc["schema"], doc["mark"], doc["tokens"], doc["fired_at"]) == (
        1, "2.5x", 400_000, NOW)
    assert not stop.latch("claude", SESSION, mark="3x", tokens=1, threshold=1, model=None,
                          at=NOW + 1)
    assert json.loads(path.read_text())["mark"] == "2.5x"
    stop.reset()                                  # a new endpoint: found by one stat
    assert stop.latched("claude", SESSION)["mark"] == "2.5x"
    path.unlink()
    assert stop.latched("claude", SESSION)["mark"] == "2.5x"   # held in memory
    assert stop.decide(bash(where, "ls")) is not None


def test_a_latch_that_cannot_be_read_raises_and_is_logged_once(where, caplog):
    from moxi_usage.ceiling import Unchecked

    record = blank()
    path = stop.latch_file("claude", SESSION)
    path.parent.mkdir(parents=True)
    path.write_text("not json")
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        for command in ("ls", "pytest"):
            with pytest.raises(Unchecked, match="is there and can't be read"):
                stop.judge(bash(where, command, record_path=record, turns_call=True))
    assert len(caplog.records) == 1
    assert "can't be read" in caplog.records[0].message
    assert stop.latched("claude", SESSION) is None        # still no latch to the listener
    assert stop.latch("claude", SESSION, mark="2.5x", tokens=1, threshold=1, model=None,
                      at=NOW)                     # a broken file is written over
    assert stop.decide(bash(where, "ls", record_path=record)) is not None


def test_an_id_that_cannot_name_a_file_has_no_latch(where):
    assert stop.latch_file("claude", "../x") is None
    assert stop.latch_file("cursor", SESSION) is None
    assert not stop.latch("claude", "../x", mark="2.5x", tokens=1, threshold=1, model=None,
                          at=NOW)
    assert stop.latched("claude", "../x") is None


def test_a_broken_judge_raises(where, monkeypatch, caplog):
    def broken(call, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(stop, "decide", broken)
    latch()
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        with pytest.raises(RuntimeError, match="boom"):
            stop.judge(bash(where, "ls", turns_call=True))
    assert caplog.records[0].message == "the stop could not check a call"


def test_the_sweep_removes_latches_past_their_age():
    old, new = stop.latch_file("claude", "old-1"), stop.latch_file("claude", "new-1")
    old.parent.mkdir(parents=True)
    for path, age in ((old, 8), (old.with_name(old.name + ".lock"), 8), (new, 1)):
        path.write_text("{}")
        os.utime(path, (NOW - age * 86400, NOW - age * 86400))
    assert stop.sweep(now=NOW, max_age_days=7) == (1, [])
    assert sorted(p.name for p in old.parent.iterdir()) == [new.name]


# --- Codex ------------------------------------------------------------------------------

def codex_call(where, tool, tool_input, *, env=None, record_path=None):
    fields = dict(harness="codex", session_id=SESSION, agent_id=None, tool=tool,
                  tool_use_id="call_1", input=tool_input, cwd=where.work,
                  record_path=record_path,
                  env=stamps(where) if env is None else env)
    return SimpleNamespace(**fields, prompts=())


def codex_latch(*, purpose=stop.RELAUNCH):
    assert stop.latch("codex", SESSION, mark="2.5x", tokens=400_000, threshold=399_000,
                      model="gpt-5.6-sol", at=NOW, purpose=purpose)


def patch(path):
    return f"*** Begin Patch\n*** Add File: {path}\n+done, left, where\n*** End Patch\n"


def test_a_codex_session_with_no_latch_runs_every_call(where):
    assert stop.decide(codex_call(where, "Bash", {"command": "pytest -q"},
                                  record_path=blank("codex"))) is None


@pytest.mark.parametrize("tool,tool_input", [
    ("Bash", {"command": "git commit -m 'wrap up'"}),
    ("Bash", {"command": "moxi comms send fleet-lead done"}),
    ("apply_patch", {"command": patch("{handoffs}/handoff.md")}),
    ("mcp__comms__send", {"to": "fleet-lead", "text": "done"}),
])
def test_a_latched_codex_session_may_still_wrap_up(where, tool, tool_input):
    codex_latch()
    filled = {k: v.format(handoffs=where.handoffs) for k, v in tool_input.items()}
    assert stop.decide(codex_call(where, tool, filled)) is None


@pytest.mark.parametrize("tool,tool_input,why", [
    ("Bash", {"command": "pytest -q"}, "pytest is not a wrap-up command"),
    ("apply_patch", {"command": patch("{work}/a.py")}, "a hand-off file must end in .md"),
    ("apply_patch", {"command": patch("{work}/notes.md")},
     "is outside the hand-off roots"),
    ("spawn_agent", {}, "spawn_agent is not a wrap-up operation"),
    ("mcp__notes__search", {}, "mcp__notes__search is not a wrap-up operation"),
])
def test_a_latched_codex_session_is_refused_the_rest(where, tool, tool_input, why):
    codex_latch()
    filled = {k: v.format(work=where.work) for k, v in tool_input.items()}
    reason = stop.decide(codex_call(where, tool, filled))
    assert reason.startswith(f"{stopped(where)} (") and why in reason
    if tool == "apply_patch" and "outside" in why:
        assert repr(filled["command"].split("*** Add File: ", 1)[1].splitlines()[0]) in reason
        assert repr(where.handoffs) in reason
    assert stop.decide(call(where, "Grep", {"pattern": "x"},
                            record_path=blank())) is None  # claude's: no latch


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_latched_queue_run_takes_path_add_and_a_new_tracked_commit(where, harness):
    env = queue_stamps(where)
    latch(purpose=stop.QUEUE)
    codex_latch(purpose=stop.QUEUE)
    make = codex_call if harness == "codex" else call
    for command in ("git add tracked.py nested/new.py",
                    "git commit -am 'finish the slice'"):
        assert stop.decide(make(where, "Bash", {"command": command}, env=env)) is None


def test_turns_runs_the_guard_on_codex_calls_in_a_stamped_session(where):
    on = loader().load(on=[], env=stamps(where)).get("usage.stop")
    assert on is not None and "codex" in on.guard.calls


# --- the hand-in roots ------------------------------------------------------------------

def rounds(where):
    """A round folder stamped for the launch, its sibling and their parent, real dirs."""
    parent = os.path.join(where.root, "designs")
    mine, sibling = os.path.join(parent, "this-round"), os.path.join(parent, "other-round")
    os.makedirs(mine)
    os.makedirs(sibling)
    return SimpleNamespace(parent=parent, mine=mine, sibling=sibling)


def with_root(where, root):
    return {**stamps(where), stop.STOP_ROOT_ENV: root}


def write(where, path, env, *, harness="claude"):
    make = codex_call if harness == "codex" else call
    if harness == "codex":
        return stop.decide(make(where, "apply_patch", {"command": patch(path)}, env=env))
    return stop.decide(make(where, "Write", {"file_path": path, "content": "x"}, env=env))


def test_the_stop_root_is_usages_stamp():
    assert stop.STOP_ROOT_ENV == "MOXI_USAGE_STOP_ROOT"


@pytest.mark.parametrize("harness", ["claude", "codex"])
def test_a_latched_run_writes_notes_under_its_handoffs_and_its_round_dir(where, harness):
    latch()
    codex_latch()
    r = rounds(where)
    env = with_root(where, r.mine)
    assert write(where, f"{where.handoffs}/handoff.md", env, harness=harness) is None
    assert write(where, f"{r.mine}/build-report.md", env, harness=harness) is None
    assert write(where, f"{r.mine}/sub/notes.md", env, harness=harness) is None


def test_the_handoff_named_in_the_queue_stop_text_accepts_each_file_tool(where):
    env = queue_stamps(where)
    latch(purpose=stop.QUEUE)
    codex_latch(purpose=stop.QUEUE)
    marker = "write the queue hand-off at "
    named = stop.stop_text(env).split(marker, 1)[1].split(", send", 1)[0]
    assert named == env[stop.STOP_HANDOFF_ENV]
    for tool, tool_input in (
            ("Write", {"file_path": named, "content": "state: left"}),
            ("Edit", {"file_path": named, "old_string": "left", "new_string": "done"}),
            ("apply_patch", {"command": patch(named)})):
        make = codex_call if tool == "apply_patch" else call
        assert stop.decide(make(where, tool, tool_input, env=env)) is None


def test_one_patch_may_add_the_round_report_and_queue_handoff(where):
    env = queue_stamps(where)
    r = rounds(where)
    report = os.path.join(r.mine, "b1-build.md")
    handoff = env[stop.STOP_HANDOFF_ENV]
    text = ("*** Begin Patch\n"
            f"*** Add File: {report}\n+result\n"
            f"*** Add File: {handoff}\n+state: done\n"
            "*** End Patch\n")
    codex_latch(purpose=stop.QUEUE)
    assert stop.decide(codex_call(
        where, "apply_patch", {"command": text},
        env={**env, stop.STOP_ROOT_ENV: r.mine})) is None
    reason = stop.decide(codex_call(where, "apply_patch", {"command": text}, env=env))
    assert repr(report) in reason
    assert repr(os.path.dirname(handoff)) in reason


@pytest.mark.parametrize("target", ["{parent}/build-report.md", "{sibling}/build-report.md",
                                    "{mine}/../other-round/build-report.md", "{mine}/a.py"])
def test_a_latched_run_is_refused_notes_outside_its_round_dir(where, target):
    latch()
    r = rounds(where)
    path = target.format(parent=r.parent, sibling=r.sibling, mine=r.mine)
    assert write(where, path, with_root(where, r.mine)).startswith(stopped(where))


@pytest.mark.parametrize("root", ["relative/round", "{missing}"])
def test_a_round_dir_that_is_not_an_existing_absolute_path_is_no_root(where, root):
    latch()
    missing = os.path.join(where.root, "no-such-round")
    env = with_root(where, root.format(missing=missing))
    assert stop.hand_in_roots(env) == (where.handoffs,)
    report = f"{missing}/build-report.md"
    reason = write(where, report, env)
    assert repr(report) in reason and repr(where.handoffs) in reason


def test_with_nothing_set_the_allowance_is_the_handoffs_and_its_own_commands(where):
    assert stop.hand_in_roots(stamps(where)) == (where.handoffs,)
    assert stop.commands() == stop.COMMANDS
    assert stop.hand_in_roots({}) == ()


# --- the hand-in commands ---------------------------------------------------------------

CAPPED = ["uv", "run", "--locked", "moxi-dev", "cap", "--", "timeout", "-s", "INT", "-k", "30",
          "170", "uv", "run", "--locked", "pytest", "<work-paths>"]
CHECK = [["moxi", "rounds", "check"], ["moxi", "rounds", "check", "--timeout-s", "<n>"]]


def allow(*commands):
    write_config("[stop]\nallow_commands = " + json.dumps(list(commands)) + "\n")


CAPPED_TEXT = ("uv run --locked moxi-dev cap -- timeout -s INT -k 30 170 uv run --locked "
               "pytest")


@pytest.mark.parametrize("command", [
    f"{CAPPED_TEXT} packages/usage/tests/test_stop.py",
    f"{CAPPED_TEXT} packages/usage/tests/test_stop.py packages/usage/tests/test_allowlist.py",
    f"{CAPPED_TEXT} '{{work}}/packages/usage/tests/test_stop.py::test_x'",
    f"cd '{{work}}' && {CAPPED_TEXT} packages/usage/tests",
    "moxi rounds check",
    "moxi rounds check --timeout-s 5400",
])
def test_a_latched_run_runs_the_commands_its_config_lists(where, command):
    allow(CAPPED, *CHECK)
    latch()
    assert stop.decide(bash(where, command.format(work=where.work))) is None


@pytest.mark.parametrize("command,why", [
    (f"{CAPPED_TEXT} /etc/hosts", "uv is not a wrap-up command"),
    (f"{CAPPED_TEXT} ../elsewhere/tests", "uv is not a wrap-up command"),
    (f"{CAPPED_TEXT} --basetemp=/var/tmp/x tests", "uv is not a wrap-up command"),
    (f"{CAPPED_TEXT}", "uv is not a wrap-up command"),
    ("uv run --locked pytest packages/usage/tests", "uv is not a wrap-up command"),
    ("timeout -s INT -k 30 170 uv run --locked pytest packages/usage/tests",
     "timeout is not a wrap-up command"),
    ("make test", "make is not a wrap-up command"),
    ("moxi rounds finish", "moxi is not a wrap-up command"),
])
def test_a_latched_run_is_refused_paths_outside_its_worktree_and_unlisted_commands(
        where, command, why):
    allow(CAPPED, *CHECK)
    latch()
    assert stop.decide(bash(where, command)) == f"{stopped(where)} ({why})"


def test_the_listed_commands_run_on_codex_too(where):
    allow(CAPPED)
    codex_latch()
    assert stop.decide(codex_call(where, "Bash", {
        "command": f"{CAPPED_TEXT} packages/usage/tests/test_stop.py"})) is None


def test_a_queue_stop_keeps_its_round_dir_and_listed_commands_but_no_self_relaunch(
        where, tmp_path):
    allow(CAPPED, *CHECK)
    latch(purpose=stop.QUEUE)
    r = rounds(where)
    env = {**queue_stamps(where), stop.STOP_ROOT_ENV: r.mine}
    handoff = env["MOXI_USAGE_STOP_HANDOFF"]
    assert stop.hand_in_roots(env) == (os.path.dirname(handoff), r.mine)
    assert stop.commands(session_env=env) == (*stop.QUEUE_COMMANDS,
                                              *(tuple(c) for c in (CAPPED, *CHECK)))
    assert write(where, f"{r.mine}/build-report.md", env) is None
    outside = f"{where.handoffs}/handoff.md"
    reason = write(where, outside, env)
    assert repr(outside) in reason
    assert repr(os.path.dirname(handoff)) in reason and repr(r.mine) in reason
    assert stop.decide(bash(where, "moxi rounds check", env=env)) is None
    relaunch = f"moxi launcher relaunch --self --handoff '{handoff}'"
    assert stop.decide(bash(where, relaunch, env=env)).endswith(
        "(moxi is not a wrap-up command)")
    run = Claude(tmp_path / "projects")
    run.use("Bash", {"command": relaunch})
    run.use("Write", {"file_path": handoff, "content": "state: left"})
    run.use("Bash", {"command": "moxi rounds check"})
    got = stop.hand_in(SESSION, harness="claude", stamps=env, cwd=where.work,
                       record_path=run.path())
    assert [step.kind for step in got.steps] == ["write", "check"]


def test_an_entry_that_is_not_a_list_of_words_lists_nothing(where):
    write_config('[stop]\nallow_commands = [["make", ""], [], ["make", "report"]]\n')
    assert stop.commands() == (*stop.COMMANDS, ("make", "report"))


# --- the hand-in state ------------------------------------------------------------------

class Claude:
    """A Claude transcript of one run, written whole after each change."""

    def __init__(self, root):
        self.t = sessions.testing.ClaudeTranscript(root, session_id=SESSION)
        self.t.user("go")

    def use(self, name, tool_input, *, result=True):
        call_id = self.t.request().tool_use(name, tool_input)
        if result:
            self.t.tool_result(call_id, "ok")
        return call_id

    def path(self):
        return str(self.t.write())


def read(where, run, *, harness="claude", root=None, **kwargs):
    env = with_root(where, root) if root else stamps(where)
    return stop.hand_in(SESSION, harness=harness, stamps=env, cwd=where.work,
                        record_path=run.path(), **kwargs)


def test_hand_in_reads_each_step_with_its_limit_and_its_end(where, tmp_path):
    allow(CAPPED, *CHECK)
    r = rounds(where)
    run = Claude(tmp_path / "projects")
    run.use("Read", {"file_path": f"{where.work}/a.py"})
    run.use("Grep", {"pattern": "x"})
    run.use("Bash", {"command": "pytest -q"})
    wrote = run.use("Write", {"file_path": f"{r.mine}/build-report.md", "content": "x"})
    committed = run.use("Bash", {"command": "git commit -m 'wrap up'"})
    run.use("Read", {"file_path": f"{r.mine}/build-report.md", "limit": 20})
    run.use("mcp__comms__send", {"to": "lead", "text": "done"})
    checked = run.use("Bash", {"command": "moxi rounds check --timeout-s 5400"})
    bare = run.use("Bash", {"command": "moxi rounds check"})
    capped = run.use("Bash", {"command": f"{CAPPED_TEXT} packages/usage/tests"}, result=False)
    got = read(where, run, root=r.mine)
    assert got.seen is True and got.reason is None
    kinds = [(step.call_id, step.tool, step.kind, step.limit_s) for step in got.steps]
    assert kinds == [(wrote, "Write", "write", None), (committed, "Bash", "commit", None),
                     (kinds[2][0], "comms", "comms", None),
                     (checked, "Bash", "check", 5400.0), (bare, "Bash", "check", 3600.0),
                     (capped, "Bash", "command", 170.0)]
    assert [step.call_id for step in got.open_steps] == [capped]
    capped_step = got.open_steps[0]
    assert capped_step.started_at is not None and capped_step.ended_at is None
    ends = [step.ended_at for step in got.steps[:-1]]
    assert all(end is not None for end in ends) and got.last_end == max(ends)
    assert all(step.ended_at >= step.started_at for step in got.steps[:-1])
    assert got.as_dict()["steps"][-1]["limit_s"] == 170.0


def test_hand_in_with_nothing_set_reads_only_todays_allowance(where, tmp_path):
    run = Claude(tmp_path / "projects")
    run.use("Bash", {"command": f"{CAPPED_TEXT} packages/usage/tests"})
    run.use("Write", {"file_path": f"{where.handoffs}/handoff.md", "content": "x"})
    got = read(where, run)
    assert got.seen is True and [step.kind for step in got.steps] == ["write"]


@pytest.mark.parametrize("tools", [[], [("Grep", {"pattern": "x"}), ("Glob", {})]])
def test_a_record_with_no_tool_calls_or_none_it_knows_reads_as_cant_see(
        where, tmp_path, tools):
    run = Claude(tmp_path / "projects")
    for name, tool_input in tools:
        run.use(name, tool_input)
    got = read(where, run)
    assert got.seen is False and got.steps == ()
    assert got.reason in ("the record holds no tool calls",
                          "none of the record's tool calls is one the stop's allowlist "
                          "knows by name")


@pytest.mark.parametrize("harness", ["muse", "grok"])
def test_a_harness_whose_tool_names_it_doesnt_know_reads_as_cant_see(where, harness):
    got = stop.hand_in(SESSION, harness=harness, stamps=stamps(where), cwd=where.work)
    assert got.seen is False and got.reason == f"usage can't tell {harness}'s tool calls apart"


class Rollout:
    """A Codex rollout of one run."""

    def __init__(self, root, *, cwd="/work/project"):
        self.r = sessions.testing.CodexRollout(root, thread_id=SESSION,
                                               meta_fields={"cwd": cwd})
        self.r.turn(cwd=cwd)

    def use(self, name, tool_input, *, kind="function_call", result=True):
        call_id = self.r.tool_call(name, tool_input, kind=kind)
        if result:
            self.r.tool_output(call_id, kind=f"{kind}_output")
        return call_id

    def path(self):
        return str(self.r.write())


def test_hand_in_reads_a_codex_rollouts_shell_and_patch_calls(where, tmp_path):
    allow(CAPPED)
    run = Rollout(tmp_path / "codex")
    committed = run.use("exec_command", {"cmd": "git commit -m 'wrap up'", "workdir": where.work})
    patched = run.use("apply_patch", patch(f"{where.handoffs}/handoff.md"),
                      kind="custom_tool_call")
    run.use("shell", {"command": ["bash", "-lc", "pytest -q"]})
    capped = run.use("shell", {"command": ["bash", "-lc",
                                           f"{CAPPED_TEXT} packages/usage/tests"]},
                     result=False)
    got = read(where, run, harness="codex")
    assert got.seen is True
    assert [(s.call_id, s.tool, s.kind, s.limit_s, s.open) for s in got.steps] == [
        (committed, "Bash", "commit", None, False),
        (patched, "apply_patch", "write", None, False),
        (capped, "Bash", "command", 170.0, True)]


def test_a_codex_rollout_of_code_mode_calls_reads_as_cant_see(where, tmp_path):
    run = Rollout(tmp_path / "codex")
    run.use("exec", 'const r = await tools.exec_command({cmd: "git status"});',
            kind="custom_tool_call")
    got = read(where, run, harness="codex")
    assert got.seen is False


def test_a_codex_rollout_that_mixes_code_mode_with_plain_calls_reads_as_cant_see(
        where, tmp_path):
    allow(*CHECK)
    run = Rollout(tmp_path / "codex")
    run.use("apply_patch", patch(f"{where.handoffs}/handoff.md"), kind="custom_tool_call")
    run.use("exec", 'await tools.exec_command({cmd: "moxi rounds check"});',
            kind="custom_tool_call", result=False)
    got = read(where, run, harness="codex")
    assert got.seen is False and got.steps == ()
    assert got.reason == "a code-mode exec call runs calls the record doesn't show"


def test_a_codex_call_runs_where_the_newest_meta_or_turn_before_it_says(where, tmp_path):
    other = os.path.join(where.root, "elsewhere")
    run = Rollout(tmp_path / "codex", cwd=where.work)
    added = f"git add -- '{where.work}/a.py'"
    first = run.use("exec_command", {"cmd": added})
    committed = run.use("exec_command", {"cmd": "git commit -m 'wrap up'"})
    run.r.turn(cwd=other)
    run.use("exec_command", {"cmd": added})
    run.r.turn(cwd=where.work)
    last = run.use("exec_command", {"cmd": added})
    got = stop.hand_in(SESSION, harness="codex", stamps=stamps(where),
                       record_path=run.path())
    assert got.seen is True
    assert [(s.call_id, s.kind) for s in got.steps] == [
        (first, "git"), (committed, "commit"), (last, "git")]


def test_a_codex_rollout_that_names_nowhere_to_run_reads_as_cant_see(where, tmp_path):
    run = Rollout(tmp_path / "codex", cwd=None)
    run.use("exec_command", {"cmd": "git commit -m 'wrap up'"})
    got = stop.hand_in(SESSION, harness="codex", stamps=stamps(where),
                       record_path=run.path())
    assert got.seen is False and got.steps == ()
    assert got.reason == "the record names no folder a call runs in"


@pytest.mark.parametrize("words,limit", [
    (["timeout", "170", "pytest"], 170.0),
    (["timeout", "-s", "INT", "-k", "30", "2m", "pytest"], 120.0),
    (["timeout", "--signal=INT", "--kill-after=30", "1.5h", "x"], 5400.0),
    (["cap", "--", "timeout", "-k", "30", "170", "x"], 170.0),
    (["timeout", "soon", "x"], None),
    (["pytest"], None),
])
def test_a_timeouts_words_name_its_limit(words, limit):
    assert stop.timeout_limit(words) == limit


@pytest.mark.parametrize("words,limit", [
    (["moxi", "rounds", "check"], 3600.0),
    (["moxi", "rounds", "check", "--timeout-s", "900"], 900.0),
    (["moxi", "rounds", "check", "--timeout-s=900"], 900.0),
    (["moxi", "rounds", "check", "--timeout-s", "0"], 3600.0),
    (["moxi", "rounds", "next"], None),
])
def test_a_checks_limit_is_its_timeout_else_the_rounds_default(words, limit):
    assert stop.check_limit(words) == limit


# --- the stop mark ----------------------------------------------------------------------

def test_stop_state_reads_the_latch_and_the_records_requests(where, tmp_path, monkeypatch):
    from moxi_usage import thresholds

    usage = sessions.testing.usage

    monkeypatch.setattr(thresholds, "STARTING_WEIGHT_CALLS", 10 ** 15)  # growth holds still

    t = sessions.testing.ClaudeTranscript(tmp_path / "projects", session_id=SESSION)
    for _ in range(4):
        t.user("go")
        t.assistant("ok", usage=usage(input_tokens=20_000, cache_read=20_000,
                                      cache_write=0), model="claude-opus-5-5")
    path = str(t.write())
    env = {**stamps(where), "MOXI_USAGE_WARN_AT": "1x"}
    under = stop.stop_state(SESSION, harness="claude", stamps=env, record_path=path)
    assert under.latched is False and under.mark == "1x" and under.context == 40_000
    assert under.threshold is not None, under.reason
    assert under.past_mark is False and under.threshold > 40_000
    t.user("go")
    t.assistant("ok", usage=usage(input_tokens=under.threshold, cache_read=1000,
                                  cache_write=0), model="claude-opus-5-5")
    past = stop.stop_state(SESSION, harness="claude", stamps=env, record_path=str(t.write()))
    assert past.past_mark is True and past.latched is False
    latch()
    held = stop.stop_state(SESSION, harness="claude", stamps=env, record_path=path)
    assert held.latched is True and held.past_mark is True


def test_stop_state_bounds_the_mark_by_the_records_context_window(where):
    model = "codex-small-window"
    write_config(f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 200000
''')
    rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")),
                                            thread_id=SESSION)
    rollout.turn(model, context_window=200_000)
    for tokens in (*((40_000,) * 4), *((120_000,) * 9), 185_000):
        rollout.user("go")
        rollout.request(sessions.testing.token_usage(
            input_tokens=tokens, cached=20_000), context_window=200_000)
    rollout.flush()
    env = {**stamps(where, "3x"), "MOXI_USAGE_WARN_AT": "2x"}

    got = stop.stop_state(SESSION, harness="codex", stamps=env,
                          record_path=str(rollout.path))

    assert (got.context, got.threshold, got.past_mark) == (185_000, 180_000, True)


def test_stop_state_with_no_mark_stamped_reads_only_the_latch(where):
    got = stop.stop_state(SESSION, harness="claude", stamps=stamps(where))
    assert (got.latched, got.past_mark, got.reason) == (False, False,
                                                        "no stop mark is stamped")
    latch()
    assert stop.stop_state(SESSION, harness="claude", stamps={}).past_mark is True


# --- the commit switch ------------------------------------------------------------------

COMMIT_MODEL = "claude-small-window"


@pytest.fixture()
def repo(where, monkeypatch):
    """`where.work` as a git repository with one commit, read with no user or system git
    config."""
    empty = os.path.join(where.root, "gitconfig")
    open(empty, "w").close()
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", empty)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # What a read of HEAD decides is tested here, not how soon a busy machine's git answers.
    monkeypatch.setattr(stop, "HEAD_READ_S", 30.0)
    git(where.work, "init", "-q")
    commit(where.work)
    return where


def git(work, *args):
    import subprocess

    done = subprocess.run(["git", "-C", work, "-c", "user.name=t", "-c",
                           "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                           *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def commit(work, message="step"):
    git(work, "commit", "-q", "--allow-empty", "-m", message)
    return git(work, "rev-parse", "HEAD")


def other_repo(tmp_path):
    """A second repository whose commit differs from the worktree's."""
    other = os.path.realpath(tmp_path / "other")
    os.makedirs(other)
    git(other, "init", "-q")
    commit(other, "elsewhere")
    return other


def commit_env(where, *, switch_on=True):
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    return {**env, stop.STOP_AT_COMMIT_ENV: "1"} if switch_on else env


def settled():
    """A fold of the four settled requests every commit record starts with."""
    fold = thresholds.Fold()
    for _ in range(4):
        fold.add(thresholds.Call(40_000, cache_read=20_000, write_5m=0, write_1h=0,
                                 model=COMMIT_MODEL))
    return fold


def settles_at(mark_name):
    """The least context of a fifth request at or past the mark it reads with."""
    fold = settled()
    candidate = thresholds.point(fold, marks=(mark_name,)).marks[mark_name].tokens
    for _ in range(20):
        future = fold.copy()
        future.add(thresholds.Call(candidate, cache_read=1_000, write_5m=0, write_1h=0,
                                   model=COMMIT_MODEL))
        limit = thresholds.point(future, marks=(mark_name,)).marks[mark_name].tokens
        if candidate >= limit:
            return candidate
        candidate = limit
    raise AssertionError(f"the {mark_name} mark did not settle")


def crossing_tokens():
    return settles_at("1x")


def model_config(model, more=""):
    write_config(f'''{more}[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 1000000
''')


class ClaudeRun:
    """A marked Claude run's record: four settled requests, then requests that make
    calls, each added only when the test says the record shows it."""

    harness = "claude"

    def __init__(self):
        model_config(COMMIT_MODEL)
        self.t = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
        for _ in range(4):
            self.t.user("go")
            self.t.assistant("ok", usage=sessions.testing.usage(
                input_tokens=20_000, cache_read=20_000, cache_write=0), model=COMMIT_MODEL)
        self.t.flush()
        self.path = str(self.t.path)

    def request(self, tokens, *call_ids):
        self.t.user("go")
        made = self.t.request(usage_block=sessions.testing.usage(
            input_tokens=tokens - 1_000, cache_read=1_000, cache_write=0),
            model=COMMIT_MODEL)
        for call_id in call_ids:
            made.tool_use("Bash", {"command": "git status"}, call_id=call_id)
        self.t.flush()


class CodexRun:
    """The same on a Codex rollout, where a request's calls come before its count."""

    harness = "codex"

    def __init__(self):
        model_config(COMMIT_MODEL)
        self.r = sessions.testing.CodexRollout(Path(sessions.root("codex")),
                                               thread_id=SESSION)
        self.r.turn(COMMIT_MODEL, context_window=1_000_000)
        for _ in range(4):
            self.r.user("go")
            self.r.request(sessions.testing.token_usage(input_tokens=40_000,
                                                        cached=20_000),
                           context_window=1_000_000)
        self.r.flush()
        self.path = str(self.r.path)

    def calls(self, *call_ids):
        for call_id in call_ids:
            self.r.tool_call("exec_command", {"cmd": "git status"}, kind="function_call",
                             call_id=call_id)
        self.r.flush()

    def count(self, tokens):
        self.r.request(sessions.testing.token_usage(input_tokens=tokens, cached=1_000),
                       context_window=1_000_000)
        self.r.flush()

    def request(self, tokens, *call_ids):
        self.calls(*call_ids)
        self.count(tokens)


def judged(where, run, call_id, *, env=None, cwd=None):
    """The stop's answer for the run's call `call_id`."""
    fields = dict(harness=run.harness, session_id=SESSION, agent_id=None, tool="Grep",
                  tool_use_id=call_id, input={"pattern": "x"},
                  cwd=where.work if cwd is None else cwd, record_path=run.path,
                  env=commit_env(where) if env is None else env)
    return stop.decide(SimpleNamespace(**fields, prompts=()))


def test_the_crossing_request_reads_under_the_hard_mark():
    model_config(COMMIT_MODEL)
    assert 50_000 < crossing_tokens() < settles_at("1.5x") - 2_000


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_with_no_commit_the_switch_latches_nothing(repo, make):
    run = make()
    run.request(41_000, "call_a")
    assert judged(repo, run, "call_a") is None
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is None
    assert stop.latched(run.harness, SESSION) is None


def test_a_commit_past_an_estimated_warn_mark_latches_and_says_so(repo):
    run = ClaudeRun()
    write_config("")                              # the run's model is no longer priced
    crossing = estimated_at(COMMIT_MODEL, "1x", hard=False, read=20_000)
    run.request(crossing, "call_x")
    assert judged(repo, run, "call_x") is None
    commit(repo.work)
    run.request(crossing + 500, "call_y")
    reason = judged(repo, run, "call_y")
    assert reason is not None and (f"The mark for {COMMIT_MODEL} is estimated from "
                                   f"standing ratios; {UPDATE}. (") in reason
    held = stop.latched("claude", SESSION)
    assert (held["mark"], held["tokens"]) == ("1x", crossing)
    assert held["estimate"] == {"model": COMMIT_MODEL, "from": None}


def test_a_commit_by_the_crossing_call_latches_at_the_next_call(repo):
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None            # the record shows its request
    commit(repo.work)
    run.request(crossing_tokens() + 500, "call_y")
    reason = judged(repo, run, "call_y")
    assert reason is not None and reason.startswith("This session is past its stop mark")
    held = stop.latched("claude", SESSION)
    assert (held["mark"], held["tokens"]) == ("1x", crossing_tokens())


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_a_crossing_read_one_call_late_keeps_the_read_before_its_call(repo, make):
    run = make()
    if make is CodexRun:
        run.calls("call_x")                               # its count is not written yet
    assert judged(repo, run, "call_x") is None
    commit(repo.work)
    if make is CodexRun:
        run.count(crossing_tokens())
        run.calls("call_y")
    else:
        run.request(crossing_tokens(), "call_x")
        run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is not None
    assert stop.latched(run.harness, SESSION)["mark"] == "1x"


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_a_commit_after_the_crossing_latches_at_the_call_after_it(repo, make):
    run = make()
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is None
    commit(repo.work)                                     # call_y commits
    run.request(crossing_tokens() + 1_000, "call_z")
    assert judged(repo, run, "call_z") is not None


@pytest.mark.parametrize("late", [False, True])
def test_two_calls_of_the_crossing_request_share_one_baseline(repo, late):
    run = ClaudeRun()
    if not late:
        run.request(crossing_tokens(), "call_x1", "call_x2")
    assert judged(repo, run, "call_x1") is None
    commit(repo.work)                                     # call_x1 commits
    if late:
        run.request(crossing_tokens(), "call_x1", "call_x2")
    assert judged(repo, run, "call_x2") is not None


def test_a_commit_before_the_crossing_is_the_baseline_and_latches_nothing(repo):
    run = ClaudeRun()
    run.request(41_000, "call_a")
    assert judged(repo, run, "call_a") is None
    commit(repo.work)                                     # call_a commits, under the mark
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is None


def test_without_the_switch_a_commit_past_the_mark_latches_nothing(repo, monkeypatch):
    run = ClaudeRun()
    monkeypatch.setattr(stop, "read_head", lambda *a: pytest.fail("HEAD was read"))
    env = commit_env(repo, switch_on=False)
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x", env=env) is None
    commit(repo.work)
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y", env=env) is None


def test_with_no_stop_mark_the_switch_reads_no_head(repo, monkeypatch):
    run = ClaudeRun()
    monkeypatch.setattr(stop, "read_head", lambda *a: pytest.fail("HEAD was read"))
    env = {**stamps(repo, "1.5x"), stop.STOP_AT_COMMIT_ENV: "1"}
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x", env=env) is None


@pytest.mark.parametrize("fails", ["baseline", "current", "all"])
def test_a_head_that_cannot_be_read_latches_nothing(repo, monkeypatch, fails):
    run = ClaudeRun()
    real = stop.read_head
    reads = iter([fails != "current", fails != "baseline"])
    monkeypatch.setattr(stop, "read_head",
                        lambda *a: real(*a) if next(reads) and fails != "all" else None)
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None
    commit(repo.work)
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is None


def test_a_head_in_another_repository_latches_nothing(repo, tmp_path):
    other = other_repo(tmp_path)
    assert stop.read_head(other)[1] != stop.read_head(repo.work)[1]
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x") is None
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y", cwd=other) is None
    commit(repo.work)
    run.request(crossing_tokens() + 1_000, "call_z")
    assert judged(repo, run, "call_z") is not None


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_a_crossing_call_in_another_repository_still_lets_the_worktree_latch(
        repo, tmp_path, make):
    other = other_repo(tmp_path)
    run = make()
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x", cwd=other) is None
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is None
    commit(repo.work)                                     # call_y commits
    run.request(crossing_tokens() + 1_000, "call_z")
    assert judged(repo, run, "call_z") is not None
    assert stop.latched(run.harness, SESSION)["mark"] == "1x"


# --- the commit switch, a process for each call ------------------------------------------

def alone(where, run, call_id, **kwargs):
    """`judged` as a process of its own judges it: nothing is held in memory."""
    stop.reset()
    return judged(where, run, call_id, **kwargs)


def kept(run):
    """What the run's switch keeps on disk, None for no file."""
    path = stop.heads_file(run.harness, SESSION)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_each_call_in_its_own_process_latches_at_the_first_commit_past_the_mark(repo, make):
    run = make()
    run.request(41_000, "call_a")
    assert alone(repo, run, "call_a") is None
    commit(repo.work)                                     # under the mark: no matter
    run.request(crossing_tokens(), "call_x")
    assert alone(repo, run, "call_x") is None
    run.request(crossing_tokens() + 500, "call_y")
    assert alone(repo, run, "call_y") is None
    commit(repo.work)                                     # call_y commits
    run.request(crossing_tokens() + 1_000, "call_z")
    assert alone(repo, run, "call_z") is not None
    held = stop.latched(run.harness, SESSION)
    assert (held["mark"], held["tokens"]) == ("1x", crossing_tokens())


def test_a_process_for_each_call_keeps_the_read_before_a_crossing_shown_late(repo):
    run = CodexRun()
    run.calls("call_x")                                   # its count is not written yet
    assert alone(repo, run, "call_x") is None
    assert list(kept(run)["heads"]) == ["call_x"]
    commit(repo.work)
    run.count(crossing_tokens())
    run.calls("call_y")
    assert alone(repo, run, "call_y") is not None


def test_the_file_drops_the_reads_of_requests_under_the_mark_and_writes_no_more_once_fixed(
        repo, monkeypatch):
    run = CodexRun()
    for n in range(3):
        run.calls(f"call_{n}")                            # judged before its count comes
        assert alone(repo, run, f"call_{n}") is None
        assert list(kept(run)["heads"]) == [f"call_{n}"]
        run.count(41_000)
    run.request(crossing_tokens(), "call_x")
    assert alone(repo, run, "call_x") is None
    git_dir, head = stop.read_head(repo.work)
    got = kept(run)
    assert (got["heads"], got["baselines"]) == ({}, {git_dir: head})
    assert (got["crossing"][0], got["crossing"][2:]) == (crossing_tokens(),
                                                         [COMMIT_MODEL, None])
    from moxi import files

    monkeypatch.setattr(files, "atomic_write", lambda *a, **k: pytest.fail("it wrote"))
    run.request(crossing_tokens() + 500, "call_y")
    assert alone(repo, run, "call_y") is None


def test_a_process_that_lives_on_writes_its_first_read_and_the_baselines_only(
        repo, monkeypatch):
    from moxi import files

    writes, real = [], files.atomic_write
    monkeypatch.setattr(files, "atomic_write",
                        lambda path, *a, **k: writes.append(path) or real(path, *a, **k))
    run = ClaudeRun()
    for n in range(3):
        run.request(41_000, f"call_{n}")
        assert judged(repo, run, f"call_{n}") is None
    assert len(writes) == 0                               # each request was shown already
    for n in range(3):
        run.request(crossing_tokens() + n, f"call_x{n}")
        assert judged(repo, run, f"call_x{n}") is None
    assert writes == [stop.heads_file("claude", SESSION)]
    commit(repo.work)                                     # the host ends; a resume goes on
    run.request(crossing_tokens() + 500, "call_y")
    assert alone(repo, run, "call_y") is not None


@pytest.mark.parametrize("judge", [alone, judged])
def test_a_session_resumed_with_a_higher_mark_fixes_its_own_baseline_past_it(repo, judge):
    run = ClaudeRun()
    first, second = crossing_tokens(), settles_at("1.5x")
    run.request(first, "call_x")
    assert judge(repo, run, "call_x") is None
    raised = {**commit_env(repo), **stamps(repo, "3x"), "MOXI_USAGE_WARN_AT": "1.5x"}
    commit(repo.work)
    run.request(first + 500, "call_y")
    assert judge(repo, run, "call_y", env=raised) is None  # past the first mark only
    run.request(second, "call_z")
    assert judge(repo, run, "call_z", env=raised) is None
    assert kept(run)["mark"] == "1.5x"
    commit(repo.work)
    run.request(second + 500, "call_w")
    assert judge(repo, run, "call_w", env=raised) is not None
    held = stop.latched("claude", SESSION)
    assert (held["mark"], held["tokens"]) == ("1.5x", second)
    assert first < held["threshold"] <= second


def test_without_the_switch_nothing_is_kept_on_disk(repo):
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert alone(repo, run, "call_x", env=commit_env(repo, switch_on=False)) is None
    assert not stop.state_dir().exists()


@pytest.mark.parametrize("content", [
    b"", b"{", b"[]", b"\xff\xfe", b'{"schema": 2, "heads": {}, "baselines": null}',
    b'{"schema": 1, "heads": {}, "baselines": null, "crossing": null}',
    *(json.dumps({"schema": 1, "mark": "1x", "heads": {}, "baselines": None, "crossing": None,
                  "latched": None, **fault}).encode() for fault in (
        {"heads": {"a": 5}}, {"heads": {"a": [1, 2]}},
        {"baselines": {"/g": 1}, "crossing": [1, 1, "m", None]}, {"baselines": {}},
        {"baselines": {}, "crossing": ["a", 1, "m", None]}, {"mark": None},
        {"latched": True})),
    b"[" * 100_000,
], ids=range(14))
def test_a_damaged_file_counts_as_none_and_the_switch_starts_again(repo, caplog, content):
    run = ClaudeRun()
    path = stop.heads_file("claude", SESSION)
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    run.request(crossing_tokens(), "call_x")
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert alone(repo, run, "call_x") is None
    assert "doesn't hold the commit switch's reads" in caplog.text
    assert kept(run)["baselines"]
    commit(repo.work)
    run.request(crossing_tokens() + 500, "call_y")
    assert alone(repo, run, "call_y") is not None


def test_a_file_that_cannot_be_read_or_written_leaves_the_call_judged(
        repo, monkeypatch, caplog):
    run = ClaudeRun()
    stop.heads_file("claude", SESSION).mkdir(parents=True)   # a folder in its place
    run.request(crossing_tokens(), "call_x")
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert judged(repo, run, "call_x") is None
        commit(repo.work)
        run.request(crossing_tokens() + 500, "call_y")
        assert judged(repo, run, "call_y") is not None    # in memory it goes on
    assert "goes on in memory" in caplog.text


@pytest.fixture()
def held_lock():
    """`held_lock(path)` has another process hold the lock of the file `path` until the
    test ends, 20 s at most."""
    import subprocess
    import sys

    code = ("import sys, time\nfrom moxi.files import lock\nwith lock(sys.argv[1]):\n"
            "    print('held', flush=True)\n    time.sleep(20)\n")
    holders = []

    def hold(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", code, f"{path}.lock"],
                                  stdout=subprocess.PIPE, text=True)
        holders.append(holder)
        assert holder.stdout.readline().strip() == "held"

    yield hold
    for holder in holders:
        holder.kill()
        holder.communicate()


def test_a_lock_another_process_holds_leaves_the_switch_in_memory(
        repo, held_lock, monkeypatch, caplog):
    run = ClaudeRun()
    held_lock(stop.heads_file("claude", SESSION))
    git_dir, _ = stop.read_head(repo.work)
    monkeypatch.setattr(stop, "read_head", lambda cwd, *a: (git_dir, git(cwd, "rev-parse",
                                                                        "HEAD")))
    monkeypatch.setattr(stop, "HEAD_READ_S", HEAD_READ_S)
    run.request(crossing_tokens(), "call_x")
    began = time.monotonic()
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        assert judged(repo, run, "call_x") is None
    assert time.monotonic() - began < 10
    assert "goes on in memory" in caplog.text and kept(run) is None
    commit(repo.work)
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is not None


def test_a_lock_another_process_holds_leaves_the_hard_mark_decided_in_time(
        repo, held_lock, monkeypatch):
    run = CodexRun()
    held_lock(stop.heads_file("codex", SESSION))
    monkeypatch.setattr(stop, "HEAD_READ_S", HEAD_READ_S)
    began = time.monotonic()
    run.calls("call_x")                                   # its count is not written yet
    judged(repo, run, "call_x")
    run.count(settles_at("1.5x"))
    assert judged(repo, run, "call_y") is not None
    assert time.monotonic() - began < 10


@pytest.mark.parametrize("left,most", [(2.0, 1.0), (0.0, 0.0), (-1.0, 0.0)])
def test_the_wait_for_the_files_lock_takes_half_of_the_time_left_at_most(
        tmp_path, monkeypatch, left, most):
    from moxi import files

    waits, real = [], files.lock
    monkeypatch.setattr(files, "lock", lambda path, *, timeout_s: waits.append(timeout_s)
                        or real(path, timeout_s=timeout_s))
    made = watch(tmp_path / "s.heads", "x", START, shows=("x", CROSSED))
    assert made.record_head(START, time.monotonic() + left) is False
    made.latch({"growth": 1}, time.monotonic() + left)
    assert len(waits) == 2 and all(0 <= wait <= most for wait in waits)
    assert stop.CommitWatch(tmp_path / "s.heads", mark="1x").latched == {"growth": 1}


def test_two_sessions_share_no_baseline(repo):
    other = "0190b000-0000-7000-8000-0000000004d2"
    assert len({stop.heads_file(harness, sid) for harness in ("claude", "codex")
                for sid in (SESSION, other)}) == 4
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert alone(repo, run, "call_x") is None
    commit(repo.work)
    stop.reset()
    again = SimpleNamespace(harness="claude", session_id=other, agent_id=None, tool="Grep",
                            tool_use_id="call_x", input={"pattern": "x"}, cwd=repo.work,
                            record_path=run.path, env=commit_env(repo), prompts=())
    assert stop.decide(again) is None                     # its own first read is the new one


# --- the commit switch, the record before git ---------------------------------------------

@pytest.fixture()
def hung_git(repo, monkeypatch):
    """`on()` puts a program that never answers in git's place, under the stop's own
    limit; `off()` gives git back. `limits` holds the limit each one was started with."""
    import sys

    from moxi import proc

    real, limits = proc.run, []

    def run(argv, **options):
        limits.append(options["timeout_s"])
        return real([sys.executable, "-c", "import time; time.sleep(60)"], **options)

    def on():
        monkeypatch.setattr(stop, "HEAD_READ_S", HEAD_READ_S)
        monkeypatch.setattr(proc, "run", run)

    def off():
        monkeypatch.setattr(proc, "run", real)
        monkeypatch.setattr(stop, "HEAD_READ_S", 30.0)

    return SimpleNamespace(on=on, off=off, limits=limits)


def asked(where, run, call_id, *, own_time=True):
    """turns' answer for the run's call `call_id` from a process of its own, the stop's
    judge held to its own time; without `own_time`, to the time a test gives a process, for
    an ask that holds what the judge decides, not how soon (see `_through_runner`)."""
    runs = importlib.import_module(f"{turns.__name__}.guards.run")
    stop.reset()
    env = commit_env(where)
    call = turns.ToolCall(run.harness, SESSION, None, "Grep", call_id, {"pattern": "x"},
                          where.work, run.path, env)
    runner = runs.GuardRunner(run.harness, env=env, settings=lambda: ([], 3000), watched=False,
                              warms=False, record=lambda *a: None, clear=lambda *a: None)
    try:
        with pytest.MonkeyPatch.context() as patch:
            if not own_time:
                patch.setattr(turns.Guard, "deadline",
                              lambda guard, max_wait_ms=0: int(PROC_WAIT_S * 1000))
            runner.reload()
        runner.load_judges(call, [stop.GUARD_ID])
        return runner.ask(call, [stop.GUARD_ID])
    finally:
        runner.close()


@pytest.mark.parametrize("make", [ClaudeRun, CodexRun])
def test_the_hard_mark_is_decided_before_git_is_asked(repo, hung_git, make):
    run = make()
    run.request(settles_at("1.5x"), "call_x")
    hung_git.on()
    answer = asked(repo, run, "call_x")
    assert answer.deny is not None and "past its stop mark" in answer.deny
    assert answer.breaks == () and hung_git.limits == []
    assert stop.latched(run.harness, SESSION)["mark"] == "1.5x"


def test_a_git_with_no_answer_is_ended_within_the_checks_own_time(repo, hung_git):
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert asked(repo, run, "call_x", own_time=False).judged == (stop.GUARD_ID,)
    before = kept(run)
    assert before["baselines"]
    commit(repo.work)                                     # call_x commits
    run.request(crossing_tokens() + 500, "call_y")
    hung_git.on()
    answer = asked(repo, run, "call_y")
    assert (answer.deny, answer.breaks, answer.judged) == (None, (), (stop.GUARD_ID,))
    # Windows' clock may not have moved since the check began.
    assert all(0 < limit <= HEAD_READ_S + 0.001 < 0.5 for limit in hung_git.limits)
    assert kept(run) == before
    hung_git.off()
    run.request(crossing_tokens() + 1_000, "call_z")
    assert "past its stop mark" in asked(repo, run, "call_z", own_time=False).deny


def test_the_records_reading_counts_towards_gits_limit(repo, monkeypatch):
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    real, took, limits = sessions.records_since, 0.2, []

    def slow(*args, **options):
        time.sleep(took)
        return real(*args, **options)

    monkeypatch.setattr(stop, "HEAD_READ_S", HEAD_READ_S)
    monkeypatch.setattr(sessions, "records_since", slow)
    monkeypatch.setattr(stop, "read_head", lambda cwd, limit: limits.append(limit))
    assert judged(repo, run, "call_x") is None
    [limit] = limits
    assert limit <= HEAD_READ_S - took + 0.05             # Windows' clock moves in steps


@pytest.mark.parametrize("alone_each", [False, True])
@pytest.mark.parametrize("shown_late", [False, True])
def test_a_head_not_known_between_two_known_ones_leaves_the_baseline(
        repo, monkeypatch, alone_each, shown_late):
    judge = alone if alone_each else judged
    run, real = CodexRun(), stop.read_head
    run.calls("call_x")
    if not shown_late:
        run.count(crossing_tokens())
    assert judge(repo, run, "call_x") is None
    commit(repo.work)                                     # call_x commits
    if shown_late:
        run.count(crossing_tokens())
    run.calls("call_y")
    monkeypatch.setattr(stop, "read_head", lambda *a: None)
    before = kept(run)
    assert judge(repo, run, "call_y") is None
    assert kept(run) == before
    monkeypatch.setattr(stop, "read_head", real)
    run.count(crossing_tokens() + 500)
    run.calls("call_z")
    assert judge(repo, run, "call_z") is not None


def test_a_call_shown_under_the_mark_as_it_is_judged_keeps_no_read(repo):
    run = ClaudeRun()
    for n in range(3):
        run.request(41_000, f"call_{n}")
        assert judged(repo, run, f"call_{n}") is None
    assert stop._record_readers["claude", SESSION].commits.heads == {}


def test_a_call_whose_record_could_not_be_read_keeps_the_head_before_it(repo):
    run = ClaudeRun()
    os.rename(run.path, run.path + ".away")
    with pytest.raises(Exception):  # noqa: B017 - whatever the read raises
        judged(repo, run, "call_x")
    os.rename(run.path + ".away", run.path)
    commit(repo.work)                                     # call_x commits
    run.request(crossing_tokens(), "call_x")
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y") is not None


START, NEXT = ("/g", "a" * 40), ("/g", "b" * 40)
CROSSED = (90, 80, "m", None)


def watch(path, call_id, head, *, shows=()):
    """One process's watch after it read `head` before `call_id` and then the record,
    which shows `shows`: a call's id, or the crossing."""
    made = stop.CommitWatch(path, mark="1x")
    made.before_call(call_id, head)
    for shown in shows:
        made.request(shown) if isinstance(shown, tuple) else made.call(shown)
    return made


def test_two_processes_at_once_share_the_first_read(tmp_path):
    path = tmp_path / "s.heads"
    first = watch(path, "x1", START)                         # both start with no file
    second = watch(path, "x2", NEXT, shows=("x1", "x2", CROSSED))
    assert first.record_head(START) is False                 # x1 runs, and commits
    assert second.record_head(NEXT) is True                 # by x1's read, met at the write
    assert stop.CommitWatch(path, mark="1x").baselines == {"/g": START[1]}


def test_two_processes_at_once_that_both_fix_keep_the_first_baseline(tmp_path):
    path = tmp_path / "s.heads"
    first = watch(path, "x1", START, shows=("x1", "x2", CROSSED))
    second = watch(path, "x2", NEXT, shows=("x1", "x2", CROSSED))
    assert first.record_head(START) is False
    assert second.record_head(NEXT) is True
    assert stop.CommitWatch(path, mark="1x").baselines == {"/g": START[1]}


def test_a_read_another_process_dropped_does_not_come_back_as_a_baseline(tmp_path):
    path = tmp_path / "s.heads"
    assert watch(path, "a", START).record_head(START) is False
    late = watch(path, "x", NEXT, shows=("a", None))        # `a`'s request was under the mark
    late.request(None)
    late.record_head(NEXT)
    assert set(json.loads(path.read_bytes())["heads"]) == {"x"}


def test_a_head_not_known_fixes_and_clears_nothing():
    made = stop.CommitWatch()
    made.before_call("x2", START)
    made.before_call("x1", None)
    made.call("x1")
    made.request(CROSSED)
    assert made.record_head(None) is False
    assert (made.baselines, made.heads) == (None, {"x2": START})
    made.call("x2")                                       # x2 ran, and committed
    made.before_call("y", NEXT)
    assert made.record_head(NEXT) is True


def test_a_call_judged_again_after_a_head_not_known_keeps_the_read_it_then_gets():
    made = stop.CommitWatch()
    made.before_call("x", None)
    made.before_call("x", START)
    made.before_call("x", NEXT)                           # the first known one stands
    made.call("x")
    made.request(CROSSED)
    assert made.record_head(NEXT) is True


def test_a_record_read_again_from_its_start_keeps_the_baselines_on_disk(tmp_path):
    path = tmp_path / "s.heads"
    made = watch(path, "x", START, shows=("x", CROSSED))
    assert made.record_head(START) is False
    made = stop.CommitWatch(path, mark="1x")
    made.restart()
    assert (made.crossed, made.crossing) == (True, CROSSED)
    assert made.record_head(NEXT) is True


def test_the_file_holds_the_newest_reads_only(tmp_path):
    path = tmp_path / "s.heads"
    for n in range(stop.HEADS_KEPT + 5):                  # calls the record never shows
        watch(path, f"c{n}", START).record_head(START)
    heads = list(json.loads(path.read_bytes())["heads"])
    assert (len(heads), heads[-1]) == (stop.HEADS_KEPT, f"c{stop.HEADS_KEPT + 4}")


def test_the_sweep_deletes_an_old_file_and_counts_latches_only(repo):
    run = ClaudeRun()
    run.request(crossing_tokens(), "call_x")
    assert alone(repo, run, "call_x") is None
    path = stop.heads_file("claude", SESSION)
    os.utime(path, (NOW, NOW))
    assert stop.sweep(now=NOW + 8 * 86400, max_age_days=7) == (0, [])
    assert not path.exists()


def test_has_commit_switch_is_on_only_for_the_stamped_value():
    assert stop.has_commit_switch({stop.STOP_AT_COMMIT_ENV: "1"}) is True
    assert stop.has_commit_switch({stop.STOP_AT_COMMIT_ENV: "0"}) is False
    assert stop.has_commit_switch({stop.STOP_AT_COMMIT_ENV: ""}) is False
    assert stop.has_commit_switch({}) is False


def test_read_head_gives_the_git_dir_and_commit_or_none(repo, tmp_path):
    found = stop.read_head(repo.work)
    assert found is not None
    assert found[1] == git(repo.work, "rev-parse", "HEAD")
    assert os.path.isabs(found[0])
    plain = tmp_path / "plain"
    plain.mkdir()
    assert stop.read_head(str(plain)) is None
    assert stop.read_head("relative/path") is None
    assert stop.read_head(None) is None


def test_read_head_reads_where_it_is_told_not_the_environments_repository(
        repo, tmp_path, monkeypatch):
    other = other_repo(tmp_path)
    here = stop.read_head(repo.work)
    monkeypatch.setenv("GIT_DIR", os.path.join(other, ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", other)
    assert stop.read_head(repo.work) == here


def test_read_head_gives_none_for_a_nul_an_unborn_branch_and_a_path_that_is_gone(
        repo, tmp_path):
    assert stop.read_head(repo.work + "\0") is None
    unborn = str(tmp_path / "unborn")
    os.makedirs(unborn)
    git(unborn, "init", "-q")
    assert stop.read_head(unborn) is None
    assert stop.read_head(str(tmp_path / "gone")) is None


def test_read_head_gives_none_when_no_git_is_on_the_path(repo, tmp_path, monkeypatch):
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    assert stop.read_head(repo.work) is None


def test_read_head_ends_a_git_that_gives_no_answer_at_its_limit_at_once(repo, monkeypatch):
    import subprocess

    from moxi import proc

    seen = []

    def run(argv, **options):
        seen.append(options)
        raise subprocess.TimeoutExpired(argv, options["timeout_s"])

    monkeypatch.setattr(proc, "run", run)
    assert stop.read_head(repo.work, 0.25) is None
    assert stop.read_head(repo.work, 0.0) is None         # no time left: none is started
    assert stop.read_head(repo.work, -1.0) is None
    [options] = seen
    assert options["timeout_s"] == 0.25
    assert options["grace_s"] == 0
    assert options["no_window"] is True
    assert options["env"] is not None


@pytest.mark.parametrize("code", [-9, 0xC000013A])
def test_read_head_reads_nothing_from_a_git_that_was_ended_before_it_finished(
        repo, monkeypatch, code):
    import subprocess

    from moxi import proc

    said = f"{repo.work}\n{'a' * 40}\n".encode()
    monkeypatch.setattr(proc, "run", lambda argv, **options: subprocess.CompletedProcess(
        argv, code, said, b""))
    assert stop.read_head(repo.work) is None


def test_importing_the_stop_imports_nothing_beyond_the_mark_module():
    import subprocess
    import sys

    code = ("import sys, os, _thread, __future__; before = set(sys.modules); "
            "import moxi_usage.stop; "
            "print(' '.join(sorted(set(sys.modules) - before)))")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True,
                         text=True, check=True).stdout.split()
    assert out == ["moxi_usage", "moxi_usage.mark", "moxi_usage.stop"]


def test_a_builder_latched_by_its_last_commit_still_hands_in(repo):
    run = ClaudeRun()
    model_config(COMMIT_MODEL, "[stop]\nallow_commands = " + json.dumps([CAPPED, *CHECK])
                 + "\n\n")
    r = rounds(repo)
    env = {**queue_stamps(repo), "MOXI_USAGE_WARN_AT": "1x",
           stop.STOP_AT_COMMIT_ENV: "1", stop.STOP_ROOT_ENV: r.mine}
    run.request(crossing_tokens(), "call_x")
    assert judged(repo, run, "call_x", env=env) is None
    commit(repo.work)                                     # the slice's commit
    run.request(crossing_tokens() + 500, "call_y")
    assert judged(repo, run, "call_y", env=env).startswith(
        "This queue run is past its stop mark")
    assert stop.latched("claude", SESSION)["purpose"] == stop.QUEUE
    assert stop.decide(bash(repo, f"{CAPPED_TEXT} packages/usage/tests/test_stop.py",
                            env=env)) is None
    assert stop.decide(bash(repo, "moxi rounds check", env=env)) is None
    report = os.path.join(r.mine, "build-report.md")
    assert stop.decide(call(repo, "Write", {"file_path": report, "content": "state: done"},
                            env=env)) is None
    assert stop.decide(call(repo, "Grep", {"pattern": "x"}, env=env)) is not None


# --- OpenCode ---------------------------------------------------------------------------

OC_MODEL = ("anthropic", "claude-small-window")


def oc_call(where, tool, tool_input, *, env=None, record_path=None, agent_id=None,
            session_id=SESSION):
    fields = dict(harness="opencode", session_id=session_id, agent_id=agent_id, tool=tool,
                  tool_use_id="call_1", input=tool_input, cwd=where.work,
                  record_path=record_path, env=stamps(where) if env is None else env)
    return SimpleNamespace(**fields, prompts=())


def oc_latch(*, purpose=stop.RELAUNCH):
    assert stop.latch("opencode", SESSION, mark="2.5x", tokens=400_000, threshold=399_000,
                      model="claude-small-window", at=NOW, purpose=purpose)


def test_turns_runs_the_guard_on_opencode_calls_in_a_stamped_session(where):
    on = loader().load(on=[], env=stamps(where)).get("usage.stop")
    assert on is not None and on.guard.calls["opencode"] == ("*",)


@pytest.mark.parametrize("tool,tool_input", [
    ("bash", {"command": "git commit -m 'wrap up'", "timeout": 120000}),
    ("bash", {"command": "git status --short", "workdir": "{work}"}),
    ("bash", {"command": "moxi comms send fleet-lead done"}),
    ("write", {"filePath": "{handoffs}/handoff.md", "content": "done"}),
    ("write", {"path": "{handoffs}/handoff.md", "content": "done"}),
    ("edit", {"filePath": "{handoffs}/handoff.md", "oldString": "a", "newString": "b"}),
    ("read", {"path": "{handoffs}/handoff.md", "limit": 50}),
    ("apply_patch", {"patchText": patch("{handoffs}/handoff.md")}),
    *[(name, {"to": "fleet-lead"}) for name in stop.OPENCODE_COMMS_TOOLS],
])
def test_a_latched_opencode_session_may_still_wrap_up(where, tool, tool_input):
    oc_latch()
    filled = {k: v.format(handoffs=where.handoffs, work=where.work)
              if isinstance(v, str) else v for k, v in tool_input.items()}
    assert stop.decide(oc_call(where, tool, filled)) is None


@pytest.mark.parametrize("tool,tool_input,why", [
    ("bash", {"command": "pytest -q"}, "pytest is not a wrap-up command"),
    ("bash", {"command": "git status --short", "workdir": "/"},
     "outside the working directory"),
    ("write", {"filePath": "{work}/a.py", "content": "x"}, "must end in .md"),
    ("write", {"filePath": "{handoffs}/a.md", "path": "{handoffs}/b.md"}, "not an object"),
    ("apply_patch", {"patchText": patch("{work}/notes.md")}, "outside the hand-off roots"),
    ("task", {"prompt": "go"}, "task is not a wrap-up operation"),
    ("comms_extra_send", {}, "comms_extra_send is not a wrap-up operation"),
    ("Skill", {"skill": "handoff"}, "Skill is not a wrap-up operation"),
    ("ToolSearch", {"query": "select:mcp__comms__send"},
     "ToolSearch is not a wrap-up operation"),
    ("mcp__comms__send", {}, "mcp__comms__send is not a wrap-up operation"),
])
def test_a_latched_opencode_session_is_refused_the_rest(where, tool, tool_input, why):
    oc_latch()
    filled = {k: v.format(handoffs=where.handoffs, work=where.work)
              for k, v in tool_input.items()}
    reason = stop.decide(oc_call(where, tool, filled))
    assert reason.startswith(f"{stopped(where)} (") and why in reason


@pytest.mark.parametrize("name,server", [
    ("Skill", None),
    ("ToolSearch", None),
    ("mcp__comms__send", "comms"),
])
def test_opencode_claude_spelled_names_are_not_hand_in_calls(name, server):
    assert stop.call_view("opencode", name, {}, server=server) is None


def oc_marked(*, compact=False, request_at=None, summary_step=None):
    """An OpenCode database with a 1M table window and a settled restart point."""
    write_config(f'''[[model]]
id = "{OC_MODEL[1]}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 1000000
''')
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    s = db.session(model=OC_MODEL, work_dir="/work/project")
    for _ in range(4):
        s.user("go", model=OC_MODEL)
        reply = s.assistant(model=OC_MODEL)
        reply.step(input_tokens=20_000, cache_read=20_000, output=10)
        reply.complete()
    if request_at is not None:
        s.user("go", model=OC_MODEL)
        reply = s.assistant(model=OC_MODEL)
        reply.step(input_tokens=request_at - 1_000, cache_read=1_000, output=10)
        reply.complete()
    summary = None
    if compact:
        summary = s.assistant(model=OC_MODEL, agent="compaction", summary=True)
        if summary_step is not None:
            summary.step(input_tokens=summary_step, cache_read=0, output=10)
    return db, s, summary


def oc_record(db, s):
    return SimpleNamespace(path=str(db.write()), session=s)


@pytest.mark.parametrize("request_at,latches", [(None, False), (200_000, True)])
def test_an_opencode_compaction_past_the_warn_mark_latches_at_the_request_before_it(
        where, request_at, latches):
    db, s, _summary = oc_marked(compact=True, request_at=request_at)
    path = str(db.write())
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    reason = stop.decide(oc_call(where, "bash", {"command": "ls"}, env=env, record_path=path,
                                  session_id=s.id))
    assert (reason is not None) is latches
    got = stop.latched("opencode", s.id)
    assert (got is not None) is latches
    if latches:
        assert got["mark"] == "1x" and got["tokens"] == 200_000


def test_an_opencode_message_read_again_is_taken_once(where):
    db, s, summary = oc_marked(compact=True, summary_step=30_000)
    path = str(db.write())
    env = {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}
    assert stop.decide(oc_call(where, "bash", {"command": "ls"}, env=env,
                               record_path=path, session_id=s.id)) is None
    reader = stop._record_readers[("opencode", s.id)]
    calls = reader.fold.calls
    summary.text("the summary goes on")            # the same message, read again whole
    db.write()
    assert stop.decide(oc_call(where, "bash", {"command": "ls"}, env=env,
                               record_path=path, session_id=s.id)) is None
    assert reader.fold.calls == calls
    assert stop.latched("opencode", s.id) is None


def test_rereads_take_each_call_request_and_marker_once():
    seen = stop.Rereads("opencode")
    call_ = SimpleNamespace(kind="tool_call", call_id="c1")
    open_ = SimpleNamespace(kind="request", request_id="r1", final=False)
    done = SimpleNamespace(kind="request", request_id="r1", final=True)
    marker = SimpleNamespace(kind="marker", marker="compaction",
                             at={"table": "message", "id": "m1"})
    message = SimpleNamespace(kind="message")
    assert [seen.again(r) for r in (call_, open_, done, marker, message)] == [False] * 5
    assert [seen.again(r) for r in (call_, open_, done, marker, message)] == \
        [True, False, True, True, False]
    assert not stop.Rereads("claude").again(call_) and not stop.Rereads("claude").again(call_)


def test_hand_in_reads_an_opencode_runs_calls_where_its_messages_run(where):
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    s = db.session(model=OC_MODEL, work_dir=where.work)
    s.user("go", model=OC_MODEL)
    reply = s.assistant(model=OC_MODEL)
    handoff = os.path.join(where.handoffs, "handoff.md")
    reply.tool("bash", {"command": "pytest -q"}, call_id="c0")
    reply.tool("write", {"filePath": handoff, "content": "done"}, call_id="c1")
    reply.tool("bash", {"command": "git commit -am 'wrap up'"}, call_id="c2")
    reply.tool("comms_send", {"to": "fleet-lead"}, call_id="c3")
    reply.tool("bash", {"command": "git status --short"}, call_id="c4", status="running")
    path = str(db.write())
    got = stop.hand_in(s.id, harness="opencode", stamps=stamps(where), record_path=path)
    assert got.seen is True, got.reason
    assert [(step.call_id, step.tool, step.kind, step.open) for step in got.steps] == [
        ("c1", "Write", "write", False), ("c2", "Bash", "commit", False),
        ("c3", "comms", "comms", False), ("c4", "Bash", "git", True)]


def test_an_opencode_run_whose_messages_name_nowhere_to_run_reads_as_cant_see(where):
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    s = db.session(model=OC_MODEL, work_dir="relative/folder")
    s.user("go", model=OC_MODEL)
    s.assistant(model=OC_MODEL).tool("bash", {"command": "git status --short"})
    got = stop.hand_in(s.id, harness="opencode", stamps=stamps(where),
                       record_path=str(db.write()))
    assert got.seen is False and got.reason == "the record names no folder a call runs in"



# --- what raises ------------------------------------------------------------------------
# A judge that can't check a call raises; None means it looked.

def marked_env(where):
    return {**stamps(where, "1.5x"), "MOXI_USAGE_WARN_AT": "1x"}


def test_a_session_whose_record_is_not_found_makes_the_judge_raise(where):
    from moxi_usage.ceiling import Unchecked

    with pytest.raises(Unchecked, match=f"no session {SESSION} found"):
        stop.judge(call(where, turns_call=True))


def test_a_record_that_cannot_be_read_makes_the_judge_raise(where, tmp_path):
    with pytest.raises(sessions.Unreadable):
        stop.judge(call(where, record_path=str(tmp_path / "gone.jsonl"), turns_call=True))


def unpriced_record(*, row="", reads=True):
    """A Claude record on a model no shipped row prices, `row` as usage's config."""
    write_config(row)
    transcript = sessions.testing.ClaudeTranscript(Path(sessions.root("claude")),
                                                   session_id=SESSION)
    for _ in range(4):
        made = sessions.testing.usage(input_tokens=20_000, cache_read=20_000, cache_write=0)
        if not reads:
            del made["cache_read_input_tokens"]
        transcript.user("go")
        transcript.assistant("ok", usage=made, model="claude-nobody-9")
    transcript.flush()
    return transcript


def test_a_stop_mark_on_a_model_with_no_price_and_no_estimate_makes_the_judge_raise(where):
    from moxi_usage.ceiling import Unchecked

    transcript = unpriced_record(reads=False)
    with pytest.raises(Unchecked, match="does not say its input tokens"):
        stop.judge(call(where, env=marked_env(where), record_path=str(transcript.path),
                        turns_call=True))


def test_a_stop_mark_on_a_price_row_that_gives_no_mark_makes_the_judge_raise(where):
    from moxi_usage.ceiling import Unchecked

    transcript = unpriced_record(row='[[model]]\nid = "claude-nobody-9"\ninput = 0.0\n'
                                     'output = 1.0\ncache_read = 0.0\n')
    with pytest.raises(Unchecked, match="1.5x mark for claude-nobody-9 can't be worked out"):
        stop.judge(call(where, env=marked_env(where), record_path=str(transcript.path),
                        turns_call=True))


def test_a_later_request_whose_mark_works_out_ends_the_fault(where):
    """The newest request decides: one that couldn't be judged raises, and a priced one
    under its mark after it lets the next call run."""
    from moxi_usage.ceiling import Unchecked

    model = "claude-small-window"
    transcript = unpriced_record(reads=False, row=f'''[[model]]
id = "{model}"
input = 10.0
output = 50.0
cache_read = 0.5
window = 100000
''')
    asked = call(where, env=marked_env(where), record_path=str(transcript.path),
                 turns_call=True)
    with pytest.raises(Unchecked):
        stop.judge(asked)
    for _ in range(4):
        transcript.user("go")
        transcript.assistant("ok", usage=sessions.testing.usage(
            input_tokens=20_000, cache_read=20_000, cache_write=0), model=model)
    transcript.flush()
    assert stop.judge(asked) is None


def test_a_stop_mark_on_a_price_row_that_does_not_read_makes_the_judge_raise(where):
    from moxi.config import ConfigError
    from moxi.paths import Layout

    transcript = marked_record()
    Layout("usage").config_file().write_text(
        '[[model]]\nid = "claude-small-window"\ninput = "dear"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="has input 'dear'"):
        stop.judge(call(where, env=marked_env(where), record_path=str(transcript.path),
                        turns_call=True))


def test_a_stop_mark_on_an_estimate_does_not_raise(where):
    transcript = unpriced_record()
    assert stop.judge(call(where, env=marked_env(where), record_path=str(transcript.path),
                           turns_call=True)) is None


def test_a_compaction_whose_warn_mark_cannot_be_worked_out_raises_until_it_latches(where):
    from moxi_usage.ceiling import Unchecked

    transcript = unpriced_record(row='[[model]]\nid = "claude-nobody-9"\ninput = 0.0\n'
                                     'output = 1.0\ncache_read = 0.0\nwindow = 100000\n')
    transcript.compaction(pre_tokens=30_000)
    transcript.flush()
    made = call(where, env=marked_env(where), record_path=str(transcript.path),
                turns_call=True)
    for _ in range(2):                           # the compaction is read once, and kept
        with pytest.raises(Unchecked, match="1x mark for claude-nobody-9"):
            stop.judge(made)
    transcript.user("go")
    transcript.assistant("ok", usage=sessions.testing.usage(
        input_tokens=89_000, cache_read=1_000, cache_write=0), model="claude-nobody-9")
    transcript.flush()                           # past the window's bound: the stop
    assert isinstance(stop.judge(made), turns.Deny)


# --- what stays None ---------------------------------------------------------------------

def opencode_call(where, *, requests=0):
    """An OpenCode main session, with `requests` finished steps of 20k."""
    root = Path(sessions.root("opencode"))
    db = sessions.testing.OpenCodeDb(root.parent, name=root.name)
    main = db.session(model=("anthropic", "claude-opus-5-5"))
    main.user("go", model=("anthropic", "claude-opus-5-5"))
    for _ in range(requests):
        reply = main.assistant(model=("anthropic", "claude-opus-5-5"))
        reply.step(input_tokens=19_000, cache_read=1_000, output=10)
        reply.complete()
    db.write()
    return SimpleNamespace(harness="opencode", session_id=main.id, agent_id=None,
                           tool="bash", tool_use_id="call_1", input={"command": "pytest"},
                           cwd=where.work, record_path=None, env=stamps(where), prompts=())


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_record_with_no_request_yet_stays_none_on_each_harness(where, harness):
    if harness == "opencode":
        made = opencode_call(where)
    else:
        made = (codex_call if harness == "codex" else call)(
            where, "Bash", {"command": "pytest"}, record_path=blank(harness))
    assert stop.judge(made) is None


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_session_with_no_stop_mark_stays_none_on_each_harness(where, harness):
    env = {"HOME": where.home}
    if harness == "opencode":
        made = SimpleNamespace(**{**vars(opencode_call(where)), "env": env})
    else:
        made = (codex_call if harness == "codex" else call)(where, "Bash",
                                                            {"command": "pytest"}, env=env)
    assert stop.judge(made) is None             # no record read, none needed


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_a_session_not_past_its_mark_stays_none_on_each_harness(where, harness):
    if harness == "opencode":
        made = opencode_call(where, requests=4)
    elif harness == "codex":
        rollout = sessions.testing.CodexRollout(Path(sessions.root("codex")),
                                                thread_id=SESSION)
        rollout.turn()
        rollout.user("go")
        for n in range(4):
            rollout.request(sessions.testing.token_usage(input_tokens=20_000, cached=10_000),
                            response_id=f"resp_{n}")
        rollout.write()
        made = codex_call(where, "Bash", {"command": "pytest"}, record_path=str(rollout.path))
    else:
        made = call(where, "Bash", {"command": "pytest"},
                    record_path=str(marked_record().path))
    assert stop.judge(made) is None


def test_the_commit_switch_outside_a_repository_raises_and_keeps_nothing(where):
    transcript = marked_record(request_at=warn_at() + 1)
    env = {**marked_env(where), "MOXI_USAGE_STOP_AT_COMMIT": "1"}
    for _ in range(2):
        stop.reset()                             # each check a new process
        assert stop.judge(call(where, env=env, record_path=str(transcript.path),
                               turns_call=True)) is None
    assert stop.latched("claude", SESSION) is None
    assert not stop.heads_file("claude", SESSION).exists()


# --- a refusal already earned stands --------------------------------------------------------

def test_a_latched_session_stays_refused_with_its_record_gone(where, tmp_path):
    latch()
    gone = str(tmp_path / "gone.jsonl")
    assert stop.judge(call(where, record_path=gone, turns_call=True)) is not None
    stop.reset()                                 # a new process reads the latch's file
    assert isinstance(stop.judge(call(where, record_path=gone, turns_call=True)), turns.Deny)


def test_a_latched_session_stays_refused_with_the_config_unreadable(where, tmp_path, caplog):
    latch()
    write_config('[stop]\ndeny_text = 3\n')
    gone = str(tmp_path / "gone.jsonl")
    with caplog.at_level(logging.WARNING, logger="moxi.usage"):
        got = stop.judge(call(where, record_path=gone, turns_call=True))
    assert isinstance(got, turns.Deny) and got.reason.startswith(stopped(where))
    assert "the stop uses its shipped words" in caplog.text


def test_a_latch_that_cannot_be_written_leaves_the_stop_as_it_is(where, monkeypatch):
    from moxi import files

    transcript = marked_record(request_at=90_000)

    def refused(*args, **kwargs):
        raise PermissionError("read-only")

    monkeypatch.setattr(files, "update", refused)
    made = call(where, env=marked_env(where), record_path=str(transcript.path),
                turns_call=True)
    assert isinstance(stop.judge(made), turns.Deny)
    assert isinstance(stop.judge(made), turns.Deny)
    assert not stop.latch_file("claude", SESSION).exists()


# --- through turns' runner, as the user's machine has it -------------------------------------

def _through_runner(where, made, caplog, env=None):
    """`made` asked of usage.stop through turns' own runner, with turns' log caught.

    These tests hold what the runner makes of a judge that raises, not how soon it does. So
    the judge gets the time a test gives a process, and a slow machine's first read isn't
    taken for one that ran over its bound; a judge that hangs still ends the ask."""
    run = importlib.import_module("moxi_turns.guards.run")
    runner = run.GuardRunner("claude", env=stamps(where) if env is None else env,
                             settings=lambda: ([], 3000),
                             record=lambda *a: None, clear=lambda *a: None)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(turns.Guard, "deadline",
                          lambda guard, max_wait_ms=0: int(PROC_WAIT_S * 1000))
            runner.reload()
        with caplog.at_level(logging.WARNING, logger="moxi.turns.guards"):
            return runner.ask(made, ["usage.stop"])
    finally:
        runner.close()


def test_through_turns_runner_a_raising_judge_lets_the_call_run_with_no_line(where, caplog):
    got = _through_runner(where, call(where, turns_call=True), caplog)
    assert got.deny is None and got.lines == () and got.broken == ()
    assert [(b.id, b.log_only) for b in got.breaks] == [("usage.stop", True)]
    assert (f"usage.stop could not check a Grep call (it raised Unchecked: no session "
            f"{SESSION} found") in caplog.text


def test_through_turns_runner_a_stop_mark_on_a_model_with_no_price_gives_no_line(
        where, caplog):
    transcript = unpriced_record(reads=False)
    env = marked_env(where)
    got = _through_runner(where, call(where, env=env, record_path=str(transcript.path),
                                      turns_call=True), caplog, env=env)
    assert got.deny is None and got.lines == () and got.broken == ()
    assert "usage.stop could not check a Grep call" in caplog.text
    assert "does not say its input tokens" in caplog.text


# --- the stamped comms command and the words file ---------------------------------------

POSIX_STAMP = "/opt/tools/bin/moxi comms"
SPACED_STAMP = "'/opt/my tools/bin/moxi' comms"
POWERSHELL_STAMP = "& 'C:\\Program Files\\moxi\\moxi.exe' comms"


def comms_stamps(where, command):
    return {**stamps(where), "MOXI_COMMS_COMMAND": command}


def test_the_stamped_commands_variable_is_comms_own():
    from moxi import modules

    found = modules.load("comms", interface=stop.COMMS_INTERFACE)
    assert found.ok, found.reason
    assert stop._comms_command_env() == found.api.COMMAND_ENV == "MOXI_COMMS_COMMAND"


@pytest.mark.parametrize("stamped", [POSIX_STAMP, SPACED_STAMP, POWERSHELL_STAMP],
                         ids=["posix", "posix-spaced", "powershell"])
@pytest.mark.parametrize("verb", stop.COMMS_VERBS)
def test_the_exact_stamped_command_passes_for_each_verb(where, stamped, verb):
    latch()
    command = f"{stamped} {verb} fleet-lead 'done now'"
    assert stop.comms_verb(command, where.home, stamped)
    assert stop.decide(bash(where, command, env=comms_stamps(where, stamped))) is None


@pytest.mark.parametrize("command", [
    "/elsewhere/bin/moxi comms send fleet-lead done",
    "/opt/tools/bin/moxi comms send fleet-lead done && rm notes.md",
    "/opt/tools/bin/moxi comms exit-session x",
    "/opt/tools/bin/moxi comms",
    "/opt/tools/bin/moxi commsx send fleet-lead done",
    "/opt/tools/bin/moxi comms send fleet-lead \"$(cat notes.md)\"",
], ids=["other-path", "second-command", "verb-outside", "no-verb", "glued", "substitution"])
def test_any_other_path_second_command_or_verb_is_refused(where, command):
    latch()
    assert not stop.comms_verb(command, where.home, POSIX_STAMP)
    reason = stop.decide(bash(where, command, env=comms_stamps(where, POSIX_STAMP)))
    assert reason is not None and reason.startswith(stopped(where))


def test_the_guard_reads_the_stamp_from_its_own_env_not_the_command(where):
    latch()
    command = "MOXI_COMMS_COMMAND='/elsewhere/moxi comms' /elsewhere/moxi comms send x y"
    assert stop.decide(bash(where, command, env=comms_stamps(where, POSIX_STAMP))) is not None
    plain = "/opt/tools/bin/moxi comms send fleet-lead done"
    assert stop.decide(bash(where, plain)) is not None, "no stamp, no full path"
    assert stop.decide(bash(where, "moxi comms send fleet-lead done")) is None


def test_a_words_file_beside_the_handoff_is_written_then_sent(where):
    latch()
    words = os.path.join(where.handoffs, "words.json")
    env = comms_stamps(where, POSIX_STAMP)
    assert stop.decide(call(where, "Write", {"file_path": words, "content": "{}"},
                            env=env)) is None
    typed = shlex.quote(words)
    command = f"{POSIX_STAMP} send fleet-lead --message-file {typed}"
    assert stop.decide(bash(where, command, env=env)) is None
    assert stop.decide(bash(where, f"moxi comms send fleet-lead --message-file {typed}",
                            env=env)) is None


@pytest.mark.parametrize("tool, tool_input, why", [
    ("Write", {"file_path": "{work}/words.json", "content": "x"}, "outside the hand-off"),
    ("Write", {"file_path": "{handoffs}/words.txt", "content": "x"}, "words file"),
    ("Edit", {"file_path": "{handoffs}/words.json", "old_string": "a", "new_string": "b"},
     ""),
])
def test_a_words_file_elsewhere_of_another_type_or_edited_is_refused(where, tool,
                                                                     tool_input, why):
    latch()
    filled = fill(tool, tool_input, work=where.work, handoffs=where.handoffs)
    reason = stop.decide(call(where, tool, filled))
    assert reason is not None and reason.startswith(stopped(where)) and why in reason


def test_the_refusal_of_another_type_names_the_words_file(where):
    latch()
    reason = stop.decide(call(where, "Write", {"file_path": f"{where.handoffs}/a.txt",
                                               "content": "x"}))
    assert "a words file for `moxi comms send --message-file`" in reason
    assert ".json" in reason


def test_codex_may_add_a_words_file_by_patch_and_nothing_more(where):
    codex_latch()
    added = codex_call(where, "apply_patch",
                       {"command": patch(f"{where.handoffs}/words.json")})
    assert stop.decide(added) is None
    changed = ("*** Begin Patch\n"
               f"*** Update File: {where.handoffs}/words.json\n@@\n-a\n+b\n"
               "*** End Patch\n")
    assert stop.decide(codex_call(where, "apply_patch", {"command": changed})) is not None
    elsewhere = codex_call(where, "apply_patch",
                           {"command": patch(f"{where.work}/words.json")})
    assert stop.decide(elsewhere) is not None


@pytest.mark.parametrize("existing", [True, False], ids=["on-disk", "earlier-in-patch"])
def test_codex_add_file_cannot_overwrite_words_on_the_host_filesystem(where, existing):
    codex_latch()
    words = Path(where.handoffs) / "words.json"
    if existing:
        words.write_text('"keep me"', encoding="utf-8")
    first = Path(where.handoffs) / ("new.json" if existing else "words.json")
    text = (f"*** Begin Patch\n*** Add File: {first}\n+{{}}\n"
            f"*** Add File: {words}\n+{{}}\n*** End Patch\n")
    reason = stop.decide(codex_call(where, "apply_patch", {"command": text}))
    assert reason and "already exists" in reason


def test_hand_in_counts_the_words_file_and_the_stamped_send(where, tmp_path):
    run = Claude(tmp_path / "projects")
    words = os.path.join(where.handoffs, "words.json")
    wrote = run.use("Write", {"file_path": words, "content": "{}"})
    sent = run.use("Bash", {
        "command": f"{POSIX_STAMP} send lead --message-file {shlex.quote(words)}"})
    other = run.use("Bash", {"command": "/elsewhere/moxi comms send lead x"})
    env = comms_stamps(where, POSIX_STAMP)
    got = stop.hand_in(SESSION, harness="claude", stamps=env, cwd=where.work,
                       record_path=run.path())
    kinds = [(step.call_id, step.kind) for step in got.steps]
    assert kinds == [(wrote, "write"), (sent, "comms")]
    assert other not in [step.call_id for step in got.steps]


# --- a words file in the folder comms names ---------------------------------------------

@pytest.fixture()
def messages(where):
    """A launch whose message files go outside the project: `env`, its environment, `dir`,
    its scratch folder, and `own`, the folder comms names without one."""
    scratch = os.path.join(where.root, "scratch", "launch-1")
    os.makedirs(scratch)
    cache = os.path.join(where.root, "cache")
    plain = {**comms_stamps(where, POSIX_STAMP), "MOXI_COMMS_CACHE_HOME": cache}
    return SimpleNamespace(dir=scratch, plain=plain,
                           env={**plain, "MOXI_LAUNCHER_SCRATCH": scratch},
                           own=os.path.join(cache, "comms", "message-files"))


def written(where, path, env, tool="Write"):
    return stop.decide(call(where, tool, {"file_path": path, "content": "{}"}, env=env))


def comms_answers(monkeypatch, api):
    """Stand `api` in for comms' API, None for no comms; returns the calls to load it."""
    loads, real = [], modules.load

    def load(name, *args, **kwargs):
        if name != "comms":
            return real(name, *args, **kwargs)
        loads.append(name)
        return SimpleNamespace(ok=api is not None, api=api, reason="not installed")

    monkeypatch.setattr(modules, "load", load)
    return loads


def test_a_words_file_goes_where_comms_names_it_and_is_sent_from_there(where, messages):
    latch()
    words = os.path.join(messages.dir, "words.json")
    assert written(where, words, messages.env) is None
    send = f"{POSIX_STAMP} send fleet-lead --message-file {shlex.quote(words)}"
    assert stop.decide(bash(where, send, env=messages.env)) is None
    assert not os.path.exists(messages.own)
    assert written(where, os.path.join(messages.own, "words.json"), messages.plain) is None
    assert not os.path.exists(messages.own), "asking makes nothing"


def test_the_place_is_the_sessions_and_never_the_guards_own(where, messages, monkeypatch):
    latch()
    words = os.path.join(messages.dir, "words.json")
    monkeypatch.setenv("MOXI_LAUNCHER_SCRATCH", messages.dir)
    assert written(where, words, messages.plain) is not None
    monkeypatch.delenv("MOXI_LAUNCHER_SCRATCH")
    monkeypatch.setenv("MOXI_COMMS_MESSAGE_FILE_DIR", "cwd")
    assert written(where, words, messages.env) is None


@pytest.mark.parametrize("name", ["note.md", "words.txt", "below/words.json"])
def test_nothing_else_is_written_in_the_place_comms_names(where, messages, name):
    latch()
    os.mkdir(os.path.join(messages.dir, "below"))
    reason = written(where, os.path.join(messages.dir, name), messages.env)
    assert reason is not None and reason.startswith(stopped(where))


def test_no_words_file_is_edited_or_read_in_the_place_comms_names(where, messages):
    latch()
    words = os.path.join(messages.dir, "words.json")
    Path(words).write_text("{}", encoding="utf-8")
    assert "already exists" in written(where, words, messages.env)
    for tool, more in (("Edit", {"old_string": "a", "new_string": "b"}), ("Read", {"limit": 5})):
        assert stop.decide(call(where, tool, {"file_path": words, **more},
                                env=messages.env)) is not None


def test_a_session_that_keeps_the_working_place_gets_no_other(where, messages):
    latch()
    env = {**messages.env, "MOXI_COMMS_MESSAGE_FILE_DIR": "cwd"}
    for place in (messages.dir, messages.own, where.work):
        reason = written(where, os.path.join(place, "words.json"), env)
        assert "outside the hand-off roots" in reason and "message-file folder" not in reason
    assert written(where, os.path.join(where.handoffs, "words.json"), env) is None


def test_codex_and_opencode_write_a_words_file_there_too(where, messages):
    codex_latch()
    oc_latch()
    words = os.path.join(messages.dir, "words.json")
    assert stop.decide(codex_call(where, "apply_patch", {"command": patch(words)},
                                  env=messages.env)) is None
    assert stop.decide(oc_call(where, "write", {"filePath": words, "content": "{}"},
                               env=messages.env)) is None
    assert stop.decide(oc_call(where, "apply_patch", {"patchText": patch(words)},
                               env=messages.env)) is None
    note = patch(os.path.join(messages.dir, "note.md"))
    assert stop.decide(codex_call(where, "apply_patch", {"command": note},
                                  env=messages.env)) is not None


def raising(_env):
    raise RuntimeError("comms broke")


@pytest.mark.parametrize("api", [
    None, SimpleNamespace(), SimpleNamespace(message_file_dir="/a/folder"),
    *(SimpleNamespace(message_file_dir=ask) for ask in (
        raising, lambda env: None, lambda env: "", lambda env: "messages",
        lambda env: b"/a/folder", lambda env: 7, lambda env: ["/a/folder"]))],
    ids=["absent", "older", "no-function", "raises", "none", "empty", "relative", "bytes",
         "number", "list"])
def test_a_comms_that_names_no_place_leaves_the_stop_as_it_was(where, messages,
                                                               monkeypatch, api):
    latch()
    comms_answers(monkeypatch, api)
    assert stop.message_file_dir(messages.env) is None
    reason = written(where, os.path.join(messages.dir, "words.json"), messages.env)
    assert reason is not None and "outside the hand-off roots" in reason
    assert written(where, os.path.join(where.handoffs, "words.json"), messages.env) is None


def test_a_comms_that_fails_is_logged_once(where, messages, monkeypatch, caplog):
    latch()
    comms_answers(monkeypatch, SimpleNamespace(message_file_dir=raising))
    with caplog.at_level(logging.WARNING):
        for _ in range(2):
            written(where, os.path.join(messages.dir, "words.json"), messages.env)
    assert caplog.text.count("comms could not name the message-file folder") == 1


def test_comms_is_asked_only_when_a_json_write_is_judged(where, messages, monkeypatch):
    latch()
    asked = []
    api = SimpleNamespace(message_file_dir=lambda env: asked.append(env) or messages.dir)
    loads = comms_answers(monkeypatch, api)
    stop.decide(call(where, "Grep", {"pattern": "x"}, env=messages.env))
    written(where, os.path.join(where.handoffs, "note.md"), messages.env)
    written(where, os.path.join(messages.dir, "note.txt"), messages.env)
    stop.decide(call(where, "Read", {"file_path": os.path.join(messages.dir, "w.json")},
                     env=messages.env))
    assert not loads and not asked
    assert written(where, os.path.join(messages.dir, "w.json"), messages.env) is None
    assert asked == [messages.env]


def test_the_refusals_say_where_a_words_file_may_go(where, messages):
    latch()
    reason = written(where, os.path.join(where.work, "words.json"), messages.env)
    assert repr(where.handoffs) in reason and repr(messages.dir) in reason
    reason = written(where, os.path.join(where.work, "words.txt"), messages.env)
    assert "directly in the folder comms names for message files" in reason


@pytest.mark.parametrize("still_there", [True, False])
def test_hand_in_counts_a_words_file_in_the_place_comms_names(where, messages, tmp_path,
                                                              still_there):
    run = Claude(tmp_path / "projects")
    words = os.path.join(messages.dir, "words.json")
    wrote = run.use("Write", {"file_path": words, "content": "{}"})
    run.use("Write", {"file_path": os.path.join(messages.dir, "note.md"), "content": "x"})
    run.use("Write", {"file_path": os.path.join(where.work, "words.json"), "content": "x"})
    rollout = Rollout(tmp_path / "codex")
    added = rollout.use("apply_patch", patch(words), kind="custom_tool_call")
    beside = os.path.join(where.handoffs, "words.json")
    also = rollout.use("apply_patch", patch(beside), kind="custom_tool_call")
    if still_there:
        for path in (words, beside):
            Path(path).write_text("{}", encoding="utf-8")
    for harness, record, ids in (("claude", run, [wrote]), ("codex", rollout, [added, also])):
        got = stop.hand_in(SESSION, harness=harness, stamps=messages.env, cwd=where.work,
                           record_path=record.path())
        assert [(step.call_id, step.kind) for step in got.steps] == \
            [(call_id, "write") for call_id in ids]


@pytest.mark.parametrize("harness", ["claude", "codex"])
@pytest.mark.parametrize("why", ["wrapper-keeps-cwd", "already-exists", "no-result-yet"])
def test_hand_in_uses_the_guards_words_file_outcome(where, messages, tmp_path, harness, why):
    live = dict(messages.env)
    draft = os.path.join(messages.dir, "words.json")
    if why == "wrapper-keeps-cwd":
        live["MOXI_COMMS_MESSAGE_FILE_DIR"] = "cwd"
    else:
        Path(draft).write_text("{}", encoding="utf-8")
    if harness == "claude":
        latch()
        run = Claude(tmp_path / "projects")
        reason = written(where, draft, live)
        call_id = run.use("Write", {"file_path": draft, "content": "{}"}, result=False)
        if why != "no-result-yet":
            run.t.tool_result(call_id, reason, is_error=True)
    else:
        codex_latch()
        run = Rollout(tmp_path / "codex")
        reason = stop.decide(codex_call(where, "apply_patch", {"command": patch(draft)},
                                       env=live))
        call_id = run.use("apply_patch", patch(draft), kind="custom_tool_call", result=False)
        if why != "no-result-yet":
            run.r.tool_output(call_id, f"Tool call blocked by PreToolUse hook: {reason}")
    assert reason and ("outside the hand-off roots" if why == "wrapper-keeps-cwd"
                       else "already exists") in reason
    got = stop.hand_in(SESSION, harness=harness, stamps=messages.env, cwd=where.work,
                       record_path=run.path())
    assert got.seen and got.steps == ()
