"""A child's reminders to its parent: `parent_reminder` on each of the person's own
prompts and, with `parent_reminder_calls`, on the main loop's tool calls of a turn; the
row's floor; the fork's first-turn line; and the launcher's texts that leave out
`moxi sessions read` for a session refused it."""

from __future__ import annotations

import os
import threading
import uuid
from dataclasses import dataclass, replace
from types import SimpleNamespace

import pytest

from moxi_launcher import (children, feed, firing, first, listen_children, listen_status,
                           listeners, parent_refuse, store)

PARENT_SID = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
REMIND = "Recall is the helper's: ask it."


def every(_name: str) -> bool:
    return True


@dataclass
class Event:
    """A session event as turns hands one to a listener."""

    event: str
    env: dict[str, str]
    harness: str = "claude"
    session_id: str | None = PARENT_SID
    text: str | None = None
    own: bool | None = None
    opens: bool | None = None
    agent_id: str | None = None
    reply_text: str | None = None
    delivery_by: str | None = None
    delivery_senders: tuple | None = None
    cwd: str | None = "/work"
    recent_turns: tuple = ()


def kid(name="helper", **values):
    """A child as a launch row records it, every key resolved."""
    settings = {key: list(spec.default) if isinstance(spec.default, list) else spec.default
                for key, spec in children.KEYS.items()}
    settings.pop("from", None)
    settings.update(preset=name, name=name, rows={},
                    report={key: spec.default for key, spec in children.REPORT_KEYS.items()})
    settings.update(values)
    return settings


@pytest.fixture
def launch(monkeypatch):
    """Record a parent launch with the given children; its endpoint claims it."""
    listen_children._calls.clear()  # noqa: SLF001 -- listener process state

    def claim(event, conn):
        rid = event.env.get(listeners.REQUEST_ENV)
        return store.get(conn, rid) if rid else None

    monkeypatch.setattr(listeners, "claim", claim)

    def make(*kids, request_id="p1", session_id=PARENT_SID):
        conn = store.connect()
        try:
            store.insert(conn, request_id=request_id, by="someone", harness="claude",
                         target="slot", cwd="/work",
                         values={"mode": "interactive", "children": list(kids)},
                         argv=["claude"], env={listeners.REQUEST_ENV: request_id},
                         posture="operator", session_id=session_id)
        finally:
            conn.close()
        return {**os.environ, listeners.REQUEST_ENV: request_id}

    yield make
    listen_children._calls.clear()  # noqa: SLF001 -- listener process state


def tool_call(env, *, agent_id=None):
    return listen_children.remind_after_tool(Event("after-tool", env, agent_id=agent_id))


# -- the keys -------------------------------------------------------------------------------


def test_the_keys_default_to_no_reminder():
    assert children.KEYS["parent_reminder"].default == ""
    assert children.KEYS["parent_reminder_calls"].default == 0
    got = children.check_child("probe", {"target": ["headless"], "parent_reminder": REMIND,
                                         "parent_reminder_calls": 8}, "claude",
                               available=every, conditions=every, briefs=every)
    assert (got.settings["parent_reminder"], got.settings["parent_reminder_calls"]) == \
        (REMIND, 8)


@pytest.mark.parametrize("value", [-1, "8", True])
def test_a_count_that_is_not_a_whole_number_of_at_least_0_is_refused(value):
    with pytest.raises(children.ChildRefused) as caught:
        children.check_child("probe", {"target": ["headless"],
                                       "parent_reminder_calls": value}, "claude",
                             available=every, conditions=every, briefs=every)
    assert caught.value.code == "child-key"
    assert "parent_reminder_calls" in caught.value.problem


def test_a_count_with_no_text_warns_and_a_count_with_text_does_not():
    bare = children.Child("probe", {"parent_reminder_calls": 8}, children.USER)
    [warning] = [w for w in children.warnings(bare) if w.startswith("parent_reminder")]
    assert "no effect" in warning
    assert children.warning_hint(warning) == \
        "set parent_reminder, or leave parent_reminder_calls out"
    full = children.Child("probe", {"parent_reminder": REMIND, "parent_reminder_calls": 8},
                          children.USER)
    assert not [w for w in children.warnings(full) if w.startswith("parent_reminder")]
    assert children.reminder_calls(bare.settings) == 0
    assert children.reminder_calls(full.settings) == 8


# -- the prompt row ---------------------------------------------------------------------------


def test_an_own_prompt_gets_the_reminder_of_a_child_that_does_not_fire(launch):
    env = launch(kid(trigger="none", parent_reminder=REMIND))
    assert listen_children.prompt(Event("prompt", env, text="hi", own=True)) == [REMIND]


def test_a_prompt_that_is_not_the_persons_own_gets_no_reminder(launch):
    env = launch(kid(trigger="none", parent_reminder=REMIND))
    assert listen_children.prompt(Event("prompt", env, text="mail", own=False)) is None
    assert listen_children.prompt(Event("prompt", env, text="mail", own=None)) is None


def test_two_childrens_reminders_come_in_the_launchs_order(launch):
    env = launch(kid("second", trigger="none", parent_reminder="Second."),
                 kid("first", trigger="none"),
                 kid("third", trigger="none", parent_reminder="Third."))
    assert listen_children.prompt(Event("prompt", env, own=True)) == ["Second.", "Third."]


def test_a_launch_with_no_reminder_answers_nothing(launch):
    env = launch(kid(trigger="none"))
    assert listen_children.prompt(Event("prompt", env, own=True)) is None


def test_a_firing_childs_reminder_comes_beside_its_firing(launch, monkeypatch):
    started = []
    monkeypatch.setattr(firing, "start", lambda job, env=None: started.append(job))
    env = launch(kid(trigger="prompt-submit", parent_reminder=REMIND))
    out = listen_children.prompt(Event("prompt", env, text="Why?", own=True))
    assert len(started) == 1 and out[-1] == REMIND
    assert [type(o).__name__ for o in out] == ["Fired", "str"]


# -- the tool-call row ------------------------------------------------------------------------


def test_the_reminder_comes_once_every_n_main_loop_calls(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=3))
    got = [tool_call(env) for _ in range(7)]
    assert got == [None, None, REMIND, None, None, REMIND, None]


def test_a_subagents_calls_are_neither_counted_nor_reminded(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=2))
    assert tool_call(env) is None
    assert [tool_call(env, agent_id="sub-1") for _ in range(5)] == [None] * 5
    assert tool_call(env) == REMIND


def test_the_count_starts_again_at_a_turns_end(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=2))
    assert tool_call(env) is None
    listen_children.turn(Event("turn", env, own=True))
    assert tool_call(env) is None
    assert tool_call(env) == REMIND


def test_a_prompt_that_opens_a_turn_starts_the_count_and_one_that_joins_does_not(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=2))
    assert tool_call(env) is None
    listen_children.prompt(Event("prompt", env, own=False, opens=False))
    assert tool_call(env) == REMIND
    assert tool_call(env) is None
    listen_children.prompt(Event("prompt", env, own=False, opens=True))
    assert tool_call(env) is None
    assert tool_call(env) == REMIND


def test_a_wake_turns_calls_are_counted_too(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=1))
    assert listen_children.remind_after_tool(
        replace(Event("after-tool", env), own=False)) == REMIND


def test_children_with_different_counts_each_come_on_their_own_call(launch):
    env = launch(kid("a", parent_reminder="A.", parent_reminder_calls=2),
                 kid("b", parent_reminder="B.", parent_reminder_calls=3),
                 kid("c", parent_reminder="C."))
    got = [tool_call(env) for _ in range(6)]
    assert got == [None, "A.", "B.", "A.", None, "A.\nB."]


def test_parallel_calls_are_each_counted_once(launch):
    env = launch(kid(parent_reminder=REMIND, parent_reminder_calls=5))
    answers = []
    lock = threading.Lock()

    def call():
        got = tool_call(env)
        with lock:
            answers.append(got)

    threads = [threading.Thread(target=call) for _ in range(40)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert answers.count(REMIND) == 8
    assert listen_children._calls[PARENT_SID] == 40  # noqa: SLF001 -- the count


def test_a_launch_with_no_call_reminder_is_left_unclaimed(launch, monkeypatch):
    env = launch(kid(parent_reminder=REMIND))

    def no_claim(event, conn):
        raise AssertionError("the row claimed")

    monkeypatch.setattr(listeners, "claim", no_claim)
    assert tool_call(env) is None
    assert listen_children._calls == {}  # noqa: SLF001 -- nothing counted


# -- the floor ------------------------------------------------------------------------------


def test_the_floor_is_zero_only_for_a_launch_with_a_call_reminder(launch):
    unstamped = {k: v for k, v in os.environ.items() if k != listeners.REQUEST_ENV}
    assert listen_children.remind_floor(Event("ready", unstamped)) == listen_status.NEVER
    unknown = {**os.environ, listeners.REQUEST_ENV: "nobody"}
    assert listen_children.remind_floor(Event("ready", unknown)) == listen_status.NEVER
    text_only = launch(kid(parent_reminder=REMIND), request_id="p1")
    assert listen_children.remind_floor(Event("ready", text_only)) == listen_status.NEVER
    count_only = launch(kid(parent_reminder_calls=4), request_id="p2",
                        session_id=str(uuid.uuid4()))
    assert listen_children.remind_floor(Event("ready", count_only)) == listen_status.NEVER
    both = launch(kid(parent_reminder=REMIND, parent_reminder_calls=4), request_id="p3",
                  session_id=str(uuid.uuid4()))
    assert listen_children.remind_floor(Event("ready", both)) == 0


def test_the_floor_reads_zero_on_a_fault(monkeypatch):
    def broken():
        raise OSError("disk")

    monkeypatch.setattr(listeners, "open_store", broken)
    env = {listeners.REQUEST_ENV: "p1"}
    assert listen_children.remind_floor(Event("ready", env)) == 0


# -- the fork's first turn ------------------------------------------------------------------


def fired_text(tmp_path, monkeypatch, **values) -> str:
    env = {**os.environ, "HOME": str(tmp_path / "home"), "MOXI_HOME": str(tmp_path / "moxi"),
           "XDG_STATE_HOME": str(tmp_path / "state")}
    child = kid(brief="Look.", lifetime="until-report", **values)
    job = firing.Job(invocation="inv-1", parent=PARENT_SID, parent_request="p1",
                     harness="claude", cwd="/work", prompt="Why?", child=child,
                     launch_s=90.0, flight_s=10.0, source=feed.PROMPT)
    firing.write_job(job, env)
    monkeypatch.setattr(firing, "_earlier", lambda _job: [])
    texts = []

    class Session:
        def launched(self, *_args, **_kwargs):
            return {"state": "open", "end": None}

        def close(self):
            pass

    turns = SimpleNamespace(find=lambda **_kwargs: Session())
    launch = lambda _job, text: texts.append(text) or firing.Launched("child-1", "sid")
    assert firing.fire(job.invocation, turns=turns, launch=launch, env=env) == 0
    return texts[0]


OWN_NOTICE = "You are the helper. Do the recall yourself."


def test_the_fork_notice_key_defaults_to_empty_and_keeps_its_text():
    assert children.KEYS["fork_notice"].default == ""
    got = children.check_child("probe", {"target": ["headless"], "fork_notice": OWN_NOTICE},
                               "claude", available=every, conditions=every, briefs=every)
    assert got.settings["fork_notice"] == OWN_NOTICE


@pytest.mark.parametrize("values", [{"parent_instructions": "Ask helper."},
                                    {"parent_reminder": REMIND}])
def test_a_fork_told_about_to_its_parent_ends_its_first_turn_with_the_general_line(
        tmp_path, monkeypatch, values):
    text = fired_text(tmp_path, monkeypatch, **values)
    assert text.endswith("\n\nYou are helper. Don't call helper; do that work yourself.")


@pytest.mark.parametrize("values", [{"parent_instructions": "Ask helper."},
                                    {"parent_reminder": REMIND}, {}])
def test_a_fork_that_sets_its_notice_ends_its_first_turn_with_it_as_written(
        tmp_path, monkeypatch, values):
    text = fired_text(tmp_path, monkeypatch, fork_notice=OWN_NOTICE, **values)
    assert text.endswith(f"\n\n{OWN_NOTICE}")
    assert "Don't call helper" not in text


@pytest.mark.parametrize("values", [{}, {"start": "fresh", "parent_reminder": REMIND},
                                    {"start": "fresh", "fork_notice": OWN_NOTICE}])
def test_a_fresh_child_or_one_its_parent_is_not_told_about_gets_no_line(
        tmp_path, monkeypatch, values):
    text = fired_text(tmp_path, monkeypatch, **values)
    assert "Don't call helper" not in text and OWN_NOTICE not in text


# -- the texts that name moxi sessions read ---------------------------------------------------


def test_with_no_refused_command_helper_nothing_is_refused(monkeypatch):
    stamp = {"MOXI_TURNS_REFUSE": "anything"}
    monkeypatch.setattr(parent_refuse, "_api", lambda: SimpleNamespace())
    assert parent_refuse.refused(stamp, first.SESSIONS_READ_COMMAND) is None
    monkeypatch.setattr(parent_refuse, "_api", lambda: None)
    assert parent_refuse.refused(stamp, first.SESSIONS_READ_COMMAND) is None

    def broken(_env, _words):
        raise ValueError("no")

    monkeypatch.setattr(parent_refuse, "_api",
                        lambda: SimpleNamespace(refused_command=broken))
    assert parent_refuse.refused(stamp, first.SESSIONS_READ_COMMAND) is None


def test_the_helper_is_asked_with_the_sessions_env_and_the_words(monkeypatch):
    asked = []
    monkeypatch.setattr(parent_refuse, "_api", lambda: SimpleNamespace(
        refused_command=lambda env, words: asked.append((env, words)) or "helper"))
    assert parent_refuse.refused({"X": "1"}, first.SESSIONS_READ_COMMAND) == "helper"
    assert asked == [({"X": "1"}, "moxi sessions read")]


def test_a_launch_whose_children_reserve_nothing_refuses_nothing(monkeypatch):
    monkeypatch.setattr(parent_refuse, "_api", lambda: pytest.fail("turns was asked"))
    assert parent_refuse.refused_in({"children": [kid()]}, "moxi sessions read") is None
    assert parent_refuse.launch_stamp({"children": [kid()]}) == {}
