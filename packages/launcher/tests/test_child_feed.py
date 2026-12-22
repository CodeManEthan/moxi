"""A reporting child's feed queue, feeder, reply rows and first-turn context."""

from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace

import pytest
from moxi import files, modules

from moxi_launcher import children, cli, feed, firing, listen_children, listeners, presets, store


PARENT = "parent-session"
CHILD = "probe"

#: For a test that needs turns itself: its kept start text, its steer into a running
#: turn, or its reading of a turn's text, without which the preset check refuses the
#: child before it warns.
needs_turns = pytest.mark.skipif(not modules.available("turns"),
                                 reason="turns is not installed")


@pytest.fixture
def feed_env(tmp_path):
    root = tmp_path / "env"
    return {**os.environ, "HOME": str(root / "home"),
            "MOXI_HOME": str(root / "moxi"),
            "XDG_STATE_HOME": str(root / "state"),
            "XDG_CONFIG_HOME": str(root / "config"),
            "XDG_DATA_HOME": str(root / "data"),
            "XDG_CACHE_HOME": str(root / "cache")}


def child(**values):
    settings = {key: list(spec.default) if isinstance(spec.default, list) else spec.default
                for key, spec in children.KEYS.items()}
    settings.pop("from", None)
    settings.update(name=CHILD, brief="Look.", lifetime="until-report", refire="feed",
                    parent_replies="feed", rows={})
    settings.update(values)
    settings["report"] = {key: spec.default for key, spec in children.REPORT_KEYS.items()}
    settings["report"].update(values.get("report", {}))
    return settings


def job(invocation="inv-1", *, source=feed.PROMPT, text="Look into this"):
    return firing.Job(invocation=invocation, parent=PARENT, parent_request="launch-1",
                      harness="claude", cwd="/work", prompt=text, child=child(),
                      launch_s=90.0, flight_s=10.0, source=source)


def read_state(env):
    return feed._read(PARENT, CHILD, env)  # noqa: SLF001 -- the queue file is the seam


def test_the_first_prompt_claims_the_empty_feed(feed_env):
    assert feed.submit(job(), feed.PROMPT, env=feed_env, at=12.0)
    state = read_state(feed_env)
    assert state["current"] == "inv-1" and state["current_at"] == 12.0
    assert state["launch_s"] == 90.0 and state["queue"] == []


def test_a_second_prompt_and_an_ask_queue_in_order_and_start_one_feeder(feed_env):
    spawned = []
    assert feed.submit(job(), feed.PROMPT, env=feed_env, spawn=lambda *_: None)
    assert not feed.submit(job("inv-2", text="second"), feed.PROMPT, env=feed_env,
                           at=13.0, spawn=lambda *args: spawned.append(args))
    assert not feed.submit(job("inv-3", source=feed.ASK, text="recall it"), feed.ASK,
                           env=feed_env, at=14.0,
                           spawn=lambda *args: spawned.append(args))
    assert [entry["kind"] for entry in read_state(feed_env)["queue"]] == \
        [feed.PROMPT, feed.ASK]
    assert len(spawned) == 2


def test_a_reply_queues_only_while_a_firing_or_work_waits(feed_env):
    assert not feed.append_reply(PARENT, "launch-1", CHILD, "answer", env=feed_env)
    feed.submit(job(), feed.PROMPT, env=feed_env, spawn=lambda *_: None)
    assert feed.append_reply(PARENT, "launch-1", CHILD, "answer", env=feed_env,
                             spawn=lambda *_: None)
    assert read_state(feed_env)["queue"][0]["kind"] == feed.REPLY
    feed.ended(PARENT, CHILD, "inv-1", env=feed_env, spawn=lambda *_: None)
    state = read_state(feed_env)
    state["queue"] = []
    feed._write(state, feed_env)  # noqa: SLF001 -- arrange an ended empty feed
    assert not feed.append_reply(PARENT, "launch-1", CHILD, "late", env=feed_env)


def test_entry_text_has_its_kind_heading_sender_and_formatted_time(monkeypatch):
    monkeypatch.setattr(feed.times, "moment", lambda at, **_kw: f"moment-{at:g}")
    entry = {"kind": feed.ASK, "text": "Where was it?", "at": 17.0}
    assert feed.format_entry(entry) == \
        "The main agent asks:\nWhere was it?\n\nSent: moment-17"

    seen = []

    class Session:
        def steer(self, text, *, by):
            seen.append((text, by))
            return SimpleNamespace(wait_started=lambda _wait_s:
                                   SimpleNamespace(KIND="started"))

        def close(self):
            pass

    monkeypatch.setattr(feed, "_session_of", lambda _row, _turns: Session())
    assert feed._steer(entry, SimpleNamespace(request_id="child-1"), object()) == "started"
    assert seen == [(feed.format_entry(entry), feed.BY[feed.ASK])]


def queued_state(env, entry, *, current="inv-old"):
    state = feed._empty(PARENT, CHILD, "launch-1")  # noqa: SLF001 -- queue fixture
    state.update(current=current, current_at=1.0, launch_s=90.0, flight_s=10.0,
                 queue=[entry])
    feed._write(state, env)  # noqa: SLF001 -- queue fixture


def entry(kind=feed.PROMPT, *, source=feed.PROMPT):
    return feed._entry(kind, "next", None if kind == feed.REPLY else job(source=source),
                       22.0)  # noqa: SLF001 -- queue fixture


def test_an_open_fork_retries_a_refused_steer_then_removes_the_entry(
        feed_env, monkeypatch):
    queued_state(feed_env, entry())
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("open", {}))
    monkeypatch.setattr(feed, "_child_row", lambda *_args: object())
    answers = iter(("refused", "started"))
    monkeypatch.setattr(feed, "_steer", lambda *_args, **_kw: next(answers))
    slept = []
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env,
                    sleep=lambda seconds: slept.append(seconds)) == 0
    assert slept == [feed.STEP_S] and read_state(feed_env)["queue"] == []


def test_an_open_fork_waits_on_one_steer_after_its_start_wait_times_out(
        feed_env, monkeypatch):
    queued_state(feed_env, entry())
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("open", {}))
    monkeypatch.setattr(feed, "_child_row", lambda *_args: object())
    waits = []
    steers = []

    class Delivery:
        def wait_started(self, wait_s):
            waits.append(wait_s)
            if len(waits) == 1:
                raise TimeoutError
            return SimpleNamespace(KIND="started")

    class Session:
        def steer(self, text, *, by, **_options):
            steers.append((text, by))
            return Delivery()

        def close(self):
            pass

    monkeypatch.setattr(feed, "_session_of", lambda _row, _turns: Session())
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env,
                    sleep=lambda _seconds: None) == 0
    assert waits == [feed.STEER_WAIT_S, feed.STEER_WAIT_S]
    assert len(steers) == 1 and read_state(feed_env)["queue"] == []


class SteeredChild:
    """A running child that records each steer's text and options, and answers the first
    `refusals` of them refused."""

    def __init__(self, refusals=0):
        self.steers = []
        self.refusals = refusals

    def steer(self, text, **options):
        self.steers.append((text, options))
        kind = "refused" if len(self.steers) <= self.refusals else "started"
        return SimpleNamespace(wait_started=lambda _wait_s: SimpleNamespace(KIND=kind))

    def close(self):
        pass


def turns_speaking(monkeypatch, newest):
    """An installed turns whose newest interface is `newest`, as the module loader
    answers for it."""
    real = modules.load

    def load(name, *, interface=None):
        if name != "turns":
            return real(name, interface=interface)
        return SimpleNamespace(ok=interface is None or interface <= newest, api=object(),
                               reason=f"turns offers no interface {interface}")

    monkeypatch.setattr(modules, "load", load)


def steer_queued(env, monkeypatch, *entries, refusals=0):
    """Run the feeder over `entries` with the child's fork open; the steers it made."""
    queued_state(env, entries[0])
    state = read_state(env)
    state["queue"] = list(entries)
    feed._write(state, env)  # noqa: SLF001 -- queue fixture
    session_obj = SteeredChild(refusals)
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("open", {}))
    monkeypatch.setattr(feed, "_child_row", lambda *_args: SimpleNamespace(request_id="c1"))
    monkeypatch.setattr(feed, "_session_of", lambda _row, _turns: session_obj)
    monkeypatch.setattr(feed.times, "moment", lambda at, **_kw: f"moment-{at:g}")
    assert feed.run(PARENT, CHILD, turns=object(), env=env, sleep=lambda _s: None) == 0
    assert read_state(env)["queue"] == []
    return session_obj.steers


def typed(queued):
    """A prompt entry marked as one the person typed."""
    return {**queued, "own": True}


def limit_notes(caplog):
    return [line for line in caplog.messages if line.startswith("child.feed-limit-kept ")]


def test_a_steered_prompt_restarts_the_childs_limit_and_ends_with_the_new_question_line(
        feed_env, monkeypatch, caplog):
    caplog.set_level("INFO", logger="moxi.launcher.feed")
    turns_speaking(monkeypatch, 8)
    [(text, options)] = steer_queued(feed_env, monkeypatch, typed(entry()))
    assert options == {"by": feed.BY[feed.PROMPT], "restart_limit": True}
    before, _, last = text.rpartition("\n\n")
    assert before == "The person's next prompt:\nnext\n\nSent: moment-22"
    assert last == ("This is a new question: search for what it needs and cover it in your "
                    "final report. If your report is already held, do that search and send "
                    "a new report.")
    assert limit_notes(caplog) == []


def test_an_older_turns_takes_prompts_as_before_and_the_feeder_logs_it_once(
        feed_env, monkeypatch, caplog):
    caplog.set_level("INFO", logger="moxi.launcher.feed")
    turns_speaking(monkeypatch, 7)
    steers = steer_queued(feed_env, monkeypatch, typed(entry()), typed(entry()),
                          refusals=2)
    assert steers == [("The person's next prompt:\nnext\n\nSent: moment-22",
                       {"by": feed.BY[feed.PROMPT]})] * 4
    assert len(limit_notes(caplog)) == 1


def test_a_prompt_entry_without_the_mark_is_steered_as_before(feed_env, monkeypatch, caplog):
    caplog.set_level("INFO", logger="moxi.launcher.feed")
    turns_speaking(monkeypatch, 8)
    unmarked = entry()
    unmarked.pop("own", None)  # as a launcher without the mark queued it
    assert steer_queued(feed_env, monkeypatch, unmarked) == [
        ("The person's next prompt:\nnext\n\nSent: moment-22", {"by": feed.BY[feed.PROMPT]})]
    assert limit_notes(caplog) == []


@pytest.mark.parametrize("kind", [feed.ASK, feed.REPLY, feed.BRIEF])
def test_only_a_prompt_restarts_the_childs_limit(feed_env, monkeypatch, caplog, kind):
    caplog.set_level("INFO", logger="moxi.launcher.feed")
    turns_speaking(monkeypatch, 8)
    queued = brief_entry("inv-old") if kind == feed.BRIEF else entry(kind, source=kind)
    [(text, options)] = steer_queued(feed_env, monkeypatch, queued)
    assert options == {"by": feed.BY[kind]}
    assert text == f"{feed.HEADINGS[kind]}\n{queued['text']}\n\nSent: moment-22"
    assert limit_notes(caplog) == []


def test_a_prompt_that_starts_a_new_child_is_its_task_without_the_new_question_line(
        feed_env, monkeypatch):
    turns_speaking(monkeypatch, 8)
    queued_state(feed_env, typed(entry()), current=None)
    started = []
    monkeypatch.setattr(firing, "start", lambda next_job, *, env: started.append(next_job))
    monkeypatch.setattr(firing, "note_fired", lambda *_args, **_kw: None)
    assert feed.run(PARENT, CHILD, turns=Turns(), env=feed_env, sleep=lambda _s: None) == 0
    assert [fired.prompt for fired in started] == ["Look into this"]


class ParentSession:
    def __init__(self):
        self.registered = []
        self.ended = []

    def register_invocation(self, invocation, child_name, **facts):
        self.registered.append((invocation, child_name, facts))

    def report_ended(self, invocation, end, reason=None, *, by=None):
        self.ended.append((invocation, end, reason, by))

    def close(self):
        pass


class Turns:
    def __init__(self, parent=None):
        self.parent = parent or ParentSession()

    def find(self, *, session_id):
        return self.parent if session_id == PARENT else None


def test_an_ended_fork_fires_a_queued_prompt_without_holding_the_feed_lock(
        feed_env, monkeypatch):
    front = entry()
    front["job"]["child"]["report_grace_s"] = 60
    front["job"]["child"]["report"]["to"] = "parent"
    front["job"]["child"]["rows"]["run_limit_s"] = 180
    queued_state(feed_env, front, current=None)
    turns = Turns()
    started = []

    def start(next_job, *, env):
        with files.lock(feed.lock_path(PARENT, CHILD, env), timeout_s=0):
            started.append(next_job)

    monkeypatch.setattr(firing, "start", start)
    monkeypatch.setattr(firing, "note_fired", lambda *_args, **_kw: None)
    assert feed.run(PARENT, CHILD, turns=turns, env=feed_env,
                    sleep=lambda _seconds: None) == 0
    assert len(started) == 1 and started[0].source == feed.PROMPT
    assert len(turns.parent.registered) == 1 and read_state(feed_env)["queue"] == []
    assert turns.parent.registered[0][2]["life_s"] == 240


def test_a_spawn_failure_ends_the_registration_and_restores_the_front_entry(
        feed_env, monkeypatch):
    front = entry(feed.ASK, source=feed.ASK)
    queued_state(feed_env, front, current=None)
    turns = Turns()
    monkeypatch.setattr(firing, "start",
                        lambda *_args, **_kw: (_ for _ in ()).throw(OSError("no spawn")))
    assert not feed._fire_front(PARENT, CHILD, front, turns, feed_env)
    state = read_state(feed_env)
    assert state["current"] is None and state["queue"][0]["id"] == front["id"]
    assert turns.parent.ended[0][1:] == (firing.LAUNCH_FAILED, "no spawn", "launcher")


def test_an_in_flight_fork_waits_for_its_end_before_the_next_fire(
        feed_env, monkeypatch):
    front = entry()
    queued_state(feed_env, front)
    states = iter((("in-flight", {}), ("ended", {})))
    monkeypatch.setattr(feed, "_invocation", lambda *_args: next(states))
    fired = []

    def fire_front(*args):
        fired.append(args[2]["id"])
        feed._remove_front(PARENT, CHILD, args[2], feed_env)  # noqa: SLF001
        return True

    monkeypatch.setattr(feed, "_fire_front", fire_front)
    slept = []
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env,
                    sleep=lambda seconds: slept.append(seconds)) == 0
    assert slept == [feed.STEP_S] and fired == [front["id"]]


def test_a_reply_is_dropped_after_the_current_fork_ends(feed_env, monkeypatch):
    front = entry(feed.REPLY)
    queued_state(feed_env, front)
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("ended", {}))
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env,
                    sleep=lambda _seconds: None) == 0
    assert read_state(feed_env)["queue"] == []


def test_an_unknown_registration_expires_at_its_launch_bound(feed_env, monkeypatch):
    front = entry()
    queued_state(feed_env, front)
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("unknown", {}))
    fired = []

    def fire_front(*args):
        fired.append(args[2]["id"])
        feed._remove_front(PARENT, CHILD, args[2], feed_env)  # noqa: SLF001
        return True

    monkeypatch.setattr(feed, "_fire_front", fire_front)
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env, clock=lambda: 91.0,
                    sleep=lambda _seconds: None) == 0
    assert fired == [front["id"]]


def test_a_duplicate_feeder_exits_without_reading_turns(feed_env, monkeypatch):
    class NoTurns:
        def find(self, **_kwargs):
            raise AssertionError("duplicate feeder read turns")

    class Busy:
        def __enter__(self):
            raise files.LockTimeout(feed.feeder_lock_path(PARENT, CHILD, feed_env), 42)

        def __exit__(self, *_args):
            pass

    original = feed.files.lock
    monkeypatch.setattr(feed.files, "lock", lambda path, **kwargs: Busy()
                        if path == feed.feeder_lock_path(PARENT, CHILD, feed_env)
                        else original(path, **kwargs))
    assert feed.run(PARENT, CHILD, turns=NoTurns(), env=feed_env) == 0


def test_the_empty_check_releases_the_feeder_claim_while_the_feed_lock_is_held(
        monkeypatch, feed_env):
    order = []

    class Claim:
        def __enter__(self):
            order.append("feeder-enter")

        def __exit__(self, *_args):
            order.append("feeder-exit")

    @contextmanager
    def feed_lock():
        order.append("feed-enter")
        yield
        order.append("feed-exit")

    def lock(path, **_kwargs):
        return Claim() if path == feed.feeder_lock_path(PARENT, CHILD, feed_env) \
            else feed_lock()

    monkeypatch.setattr(feed.files, "lock", lock)
    monkeypatch.setattr(feed, "_read", lambda *_args: {"queue": []})
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env) == 0
    assert order == ["feeder-enter", "feed-enter", "feeder-exit", "feed-exit"]


class Closed:
    def close(self):
        pass


def event(*, own=True, reply_text=None):
    return SimpleNamespace(own=own, reply_text=reply_text, session_id=PARENT, harness="claude",
                           env={listeners.REQUEST_ENV: "launch-1"}, child_of=None,
                           child=None, lifetime=None)


def test_reply_rows_feed_only_the_new_suffix_of_an_own_turn(monkeypatch):
    row = SimpleNamespace(request_id="launch-1", values={"children": [child()]},
                          child_of=None, child=None, lifetime=None)
    monkeypatch.setattr(listeners, "open_store", lambda: Closed())
    monkeypatch.setattr(listeners, "claim", lambda _event, _conn: row)
    sent = []
    monkeypatch.setattr(feed, "append_reply",
                        lambda _parent, _request, _child, text, **_kw: sent.append(text) or True)
    listen_children._replied.clear()  # noqa: SLF001 -- listener process state
    listen_children.after_tool(event(reply_text="First"))
    listen_children.turn(event(reply_text="First and second"))
    listen_children.after_tool(event(own=False, reply_text="background"))
    assert sent == ["First", " and second"]
    assert listen_children._replied == {}  # noqa: SLF001 -- ended turn clears it


@needs_turns
def test_parent_instructions_join_the_start_context(monkeypatch):
    row = SimpleNamespace(values={"children": [child(parent_instructions="Answer now."),
                                               child(name="manual", trigger="none",
                                                     parent_instructions="Use recall.")]})
    monkeypatch.setattr(listeners, "open_store", lambda: Closed())
    monkeypatch.setattr(store, "get", lambda _conn, _request: row)
    start_event = SimpleNamespace(event="start", env={listeners.REQUEST_ENV: "launch-1"})
    monkeypatch.setattr(listeners, "claim", lambda _event, _conn: row)
    kept, lines = listen_children.start(start_event)
    assert kept.text.splitlines() == ["Answer now.", "Use recall."]
    assert "moxi launcher child manual" in lines


def test_feed_and_wait_awaits_a_reply_only_for_a_prompt():
    duties = []

    class Duty:
        def __init__(self, **facts):
            duties.append(facts)

        def stamp(self):
            return "duty"

    turns = SimpleNamespace(Duty=Duty, REPORT_ENV="REPORT")
    for source in (feed.PROMPT, feed.ASK):
        next_job = job(source=source)
        next_job = replace(next_job, child=child(
            parent_replies="feed-and-wait", report={"to": "parent"}))
        firing._duty(turns, next_job, None)  # noqa: SLF001 -- duty stamp is the seam
    assert duties[0]["await_by"] == feed.BY[feed.REPLY]
    assert duties[1]["await_by"] is None


@needs_turns
def test_feed_notice_and_ask_heading_are_added_to_an_ask_started_fork(
        feed_env, monkeypatch):
    next_job = job(source=feed.ASK, text="Find the old decision")
    firing.write_job(next_job, feed_env)
    monkeypatch.setattr(firing, "_earlier", lambda _job: [])
    launched_text = []

    class Session:
        def launched(self, *_args, **_kwargs):
            return {"state": "open", "end": None}

        def close(self):
            pass

    turns = SimpleNamespace(find=lambda **_kwargs: Session())
    launch = lambda _job, text: launched_text.append(text) or firing.Launched("child-1", "sid")
    assert firing.fire(next_job.invocation, turns=turns, launch=launch, env=feed_env) == 0
    assert children.ASK_HEADING in launched_text[0]
    assert "Find the old decision" in launched_text[0]
    assert launched_text[0].endswith(feed.FEED_NOTICE)


def test_feed_notice_is_not_added_to_a_with_parent_child(feed_env, monkeypatch):
    next_job = replace(job(), child=child(lifetime="with-parent"))
    firing.write_job(next_job, feed_env)
    monkeypatch.setattr(firing, "_earlier", lambda _job: [])
    launched_text = []

    class Session:
        def launched(self, *_args, **_kwargs):
            return {"state": "open", "end": None}

        def close(self):
            pass

    turns = SimpleNamespace(find=lambda **_kwargs: Session())
    launch = lambda _job, text: launched_text.append(text) or firing.Launched("child-1", "sid")
    assert firing.fire(next_job.invocation, turns=turns, launch=launch, env=feed_env) == 0
    assert not launched_text[0].endswith(feed.FEED_NOTICE)


def test_with_parent_warns_but_feed_capability_gaps_refuse():
    warning_child = children.Child(
        "probe", {"lifetime": "with-parent", "refire": "feed"}, children.USER)
    assert "has no effect" in children.warnings(warning_child)[0]

    runs = {"target": ["slot"], "trigger": "prompt-submit", "hold": "until-report",
            "delivery": "with-prompt", "lifetime": "until-report",
            "report": {"to": "parent"}}
    problems = children.check_child_problems(
        "probe", {**runs, "harness": "opencode", "refire": "feed"}, "claude",
        available=lambda _name: True, conditions=lambda _name: True,
        briefs=lambda _name: True)
    assert any(problem.code == "not-yet" and "cannot steer" in problem.problem
               for problem in problems)
    problems = children.check_child_problems(
        "probe", {**runs, "parent_replies": "feed"}, "opencode",
        available=lambda _name: True, conditions=lambda _name: True,
        briefs=lambda _name: True)
    assert any(problem.code == "not-yet" and "cannot read" in problem.problem
               for problem in problems)


def test_feed_checks_follow_turns_adapter_capabilities(monkeypatch):
    asked = []

    class Turns:
        @staticmethod
        def adapter_capabilities(harness):
            asked.append(harness)
            return frozenset({"reply-text", "steer"})

    loaded = SimpleNamespace(ok=True, api=Turns())
    monkeypatch.setattr(children.modules, "load", lambda _name, **_kwargs: loaded)
    runs = {"target": ["slot"], "trigger": "prompt-submit", "hold": "until-report",
            "delivery": "with-prompt", "lifetime": "until-report",
            "report": {"to": "parent"}}
    problems = children.check_child_problems(
        "probe", {**runs, "harness": "opencode", "refire": "feed",
                  "parent_replies": "feed"}, "opencode",
        available=lambda _name: True, conditions=lambda _name: True,
        briefs=lambda _name: True)

    assert not [problem for problem in problems if problem.code == "not-yet"]
    assert asked == ["opencode", "opencode"]


def test_preset_check_prints_the_with_parent_warning():
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[child.probe]\nlifetime = "with-parent"\nrefire = "feed"\n',
                    encoding="utf-8")
    found = presets.check(available=lambda _name: True)
    warnings = [problem for problem in found if problem.code == "child-warning"]
    assert len(warnings) == 1 and "has no effect" in warnings[0].problem


@needs_turns
def test_preset_check_warns_when_parent_replies_have_no_feed_queue():
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[child.probe]\nparent_replies = "feed-and-wait"\n',
                    encoding="utf-8")
    found = presets.check(available=lambda _name: True)
    warnings = [problem for problem in found if problem.code == "child-warning"]
    assert len(warnings) == 1
    assert "no effect without refire" in warnings[0].problem
    assert warnings[0].hint == 'set refire = "feed", or parent_replies = "none"'


def child_warnings(text: str) -> list:
    path = presets.path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    found = presets.check(available=lambda _name: True)
    return [problem for problem in found if problem.code == "child-warning"]


@needs_turns
def test_preset_check_warns_that_late_report_needs_a_with_prompt_child():
    [warning] = child_warnings('[child.probe]\nlate_report = "wake"\n')
    assert warning.problem.startswith("late_report has no effect with delivery = "
                                      '"while-running"')
    assert warning.hint == 'set delivery = "with-prompt", or leave late_report out'
    assert child_warnings('[child.probe]\ndelivery = "with-prompt"\n'
                          'late_report = "wake"\n') == []


def test_preset_check_warns_that_a_while_running_childs_findings_show():
    report = '\n[child.probe.report]\nto = "parent"\nstream_findings = true\n'
    [warning] = child_warnings('[child.probe]\n' + report)
    assert warning.problem.startswith('stream_findings with delivery = "while-running"')
    assert warning.hint == 'set delivery = "with-prompt", or stream_findings = false'
    assert child_warnings('[child.probe]\ndelivery = "with-prompt"\n' + report) == []


def test_child_command_says_when_an_ask_was_queued(monkeypatch, capsys):
    monkeypatch.setattr(firing, "fire_one", lambda *_args, **_kwargs: None)
    assert cli.main(["child", CHILD, "find it"]) == 0
    assert capsys.readouterr().out == f"child {CHILD} queued for its running fork\n"


def test_feed_paths_hash_both_session_and_child(feed_env):
    path = feed.state_path("../../parent", "../child", feed_env)
    assert path.parent.name == feed.FEEDS and path.name.endswith(".json")
    assert "parent" not in path.name and "child" not in path.name


def test_replies_are_not_fed_to_a_child_a_prompt_replaces(monkeypatch):
    row = SimpleNamespace(request_id="launch-1",
                          values={"children": [child(refire="replace")]},
                          child_of=None, child=None, lifetime=None)
    monkeypatch.setattr(listeners, "open_store", lambda: Closed())
    monkeypatch.setattr(listeners, "claim", lambda _event, _conn: row)
    sent = []
    monkeypatch.setattr(feed, "append_reply",
                        lambda _parent, _request, _child, text, **_kw: sent.append(text) or True)
    listen_children._replied.clear()  # noqa: SLF001 -- listener process state
    listen_children.after_tool(event(reply_text="First"))
    listen_children.turn(event(reply_text="First and second"))
    assert sent == []


def test_the_rest_of_a_brief_queues_only_for_its_current_invocation(feed_env):
    spawned = []
    assert not feed.append_brief(PARENT, "launch-1", CHILD, "inv-1", "hits",
                                 env=feed_env)
    feed.submit(job(), feed.PROMPT, env=feed_env, spawn=lambda *_: None)
    assert not feed.append_brief(PARENT, "launch-1", CHILD, "inv-0", "hits",
                                 env=feed_env, spawn=lambda *args: spawned.append(args))
    assert not feed.append_brief(PARENT, "launch-1", CHILD, "inv-1", "", env=feed_env)
    assert feed.append_brief(PARENT, "launch-1", CHILD, "inv-1", "hits", env=feed_env,
                             at=30.0, spawn=lambda *args: spawned.append(args))
    [queued] = read_state(feed_env)["queue"]
    assert queued["kind"] == feed.BRIEF and queued["invocation"] == "inv-1"
    assert queued["text"] == "hits" and queued["job"] is None
    assert len(spawned) == 1


def test_the_rest_of_a_brief_reads_under_its_heading(monkeypatch):
    monkeypatch.setattr(feed.times, "moment", lambda at, **_kw: f"moment-{at:g}")
    assert feed.format_entry({"kind": feed.BRIEF, "text": "the hits", "at": 3.0}) == \
        "The rest of your brief:\nthe hits\n\nSent: moment-3"


def brief_entry(invocation):
    return feed._entry(feed.BRIEF, "hits", None, 22.0,  # noqa: SLF001 -- queue fixture
                       invocation=invocation)


def test_the_rest_of_a_brief_is_steered_into_its_own_invocation(feed_env, monkeypatch):
    queued_state(feed_env, brief_entry("inv-old"))
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("open", {}))
    monkeypatch.setattr(feed, "_child_row", lambda *args: SimpleNamespace(invocation=args[3]))
    steered = []
    monkeypatch.setattr(feed, "_steer", lambda entry, row, _turns, **_kw: steered.append(
        (entry["kind"], row.invocation)) or "started")
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env, sleep=lambda _s: None) == 0
    assert steered == [(feed.BRIEF, "inv-old")]
    assert read_state(feed_env)["queue"] == []


@pytest.mark.parametrize("current", [None, "inv-new"])
def test_the_rest_of_a_brief_for_an_invocation_no_longer_current_is_dropped(
        feed_env, monkeypatch, current):
    queued_state(feed_env, brief_entry("inv-old"), current=current)
    monkeypatch.setattr(feed, "_invocation", lambda *_args: ("open", {}))
    monkeypatch.setattr(feed, "_steer", lambda *_args, **_kw: pytest.fail("steered"))
    monkeypatch.setattr(feed, "_fire_front", lambda *_args: pytest.fail("fired"))
    assert feed.run(PARENT, CHILD, turns=object(), env=feed_env, sleep=lambda _s: None) == 0
    assert read_state(feed_env)["queue"] == []
