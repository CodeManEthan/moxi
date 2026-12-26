"""The ACP chat feed, options, cancel and release: host, socket, page reader and handlers."""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from fake_harness import FakeHarness
from moxi_turns import pagehandlers, pagereader
from moxi_turns.acp.chat import Chat
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import Sessions
from moxi_turns.acp.profiles import test_profile as make_test_profile
from moxi_turns.acp.wire import AcpError
from moxi_turns.client import Session
from moxi_turns.harness import CommandRequest
from moxi_turns.results import Lost, Refused

FAKE = Path(__file__).with_name("fake_acp_agent.py")
LIVE_S = 10.0


def launch_test_host(profile=None, *, cwd, env=None, **kw):
    profile = profile or make_test_profile((sys.executable, str(FAKE)))
    return launch(profile, cwd=cwd, env=env, **kw)


@contextlib.contextmanager
def hosted(tmp_path, profile=None, *, env=None, **kw):
    host, endpoint = launch_test_host(profile, cwd=tmp_path, env=env, **kw)
    try:
        yield host, endpoint
    finally:
        endpoint.stop("the test ended")
        assert endpoint.wait_closed(10)


def until(check, timeout=LIVE_S):
    deadline = time.monotonic() + timeout
    while not (found := check()):
        assert time.monotonic() < deadline, "it never came"
        time.sleep(0.02)
    return found


def logged(log: Path) -> list[dict]:
    # Only a line break ends a frame: text may hold other characters `splitlines` breaks at.
    return [json.loads(line) for line in log.read_text(encoding="utf-8").split("\n") if line]


def latest(feed: dict) -> dict[str, dict]:
    """The newest change of each item in a `chat` answer."""
    items: dict[str, dict] = {}
    for item in feed["items"]:
        items[item["id"]] = item
    return items


def self_starting():
    return replace(make_test_profile((sys.executable, str(FAKE))), late_grace_ms=0)


# -- the projection ------------------------------------------------------------------------

def test_contiguous_chunks_join_and_each_change_takes_the_next_cursor():
    seen = []
    chat = Chat(lambda items, cursor: seen.append((items, cursor)))
    assert chat.empty
    first = chat.append("message", "Hel", group="g1", role="agent")
    assert chat.append("message", "lo", group="g1", role="agent") == first
    other = chat.append("message", "next", group="g2", role="agent")
    assert other != first
    assert chat.append("message", "!", group="g1", role="agent") not in (first, other)
    assert [cursor for _, cursor in seen] == [1, 2, 3, 4]
    feed = chat.read()
    assert feed["cursor"] == 4
    assert [(item["id"], item["text"], item["cursor"]) for item in feed["items"]] == [
        (first, "Hello", 2), (other, "next", 3), (feed["items"][2]["id"], "!", 4)]
    assert [item["cursor"] for item in chat.read(2)["items"]] == [3, 4]
    assert [item["text"] for item in chat.read(1)["items"]] == ["Hello", "next", "!"]
    assert chat.read(4) == {"items": [], "cursor": 4, "more": False}
    assert chat.change(first, state="done") and not chat.change("nope", state="done")
    assert [(item["id"], item["state"], item["cursor"]) for item in chat.read(4)["items"]] == [
        (first, "done", 5)]
    assert [item["id"] for item in chat.read()["items"]] == [
        other, feed["items"][2]["id"], first]


def test_a_long_answer_in_small_pieces_is_kept_and_read_once():
    chat = Chat(lambda items, cursor: None)
    piece = "abcdefgh"
    for _ in range(2_500):
        chat.append("message", piece, group="g1", role="agent")
    feed = chat.read()
    assert feed["cursor"] == 2_500
    assert [(item["text"], item["cursor"]) for item in feed["items"]] == [
        (piece * 2_500, 2_500)]
    assert len(json.dumps(feed)) < 2 * len(piece) * 2_500
    assert [item["cursor"] for item in chat.read(1_000)["items"]] == [2_500]


def test_a_bounded_read_carries_what_fits_and_says_there_is_more():
    chat = Chat(lambda items, cursor: None)
    ids = [chat.add("message", role="agent", text=str(n) * 100) for n in range(6)]
    size = len(json.dumps(chat.read()["items"][0], separators=(",", ":")))
    first = chat.read(most_bytes=3 * (size + 5))
    assert [item["id"] for item in first["items"]] == ids[:3]
    assert first["more"] is True and first["cursor"] == 3
    # One read since, an item already carried and one not yet carried change.
    chat.change(ids[1], state="done")
    chat.change(ids[4], state="done")
    second = chat.read(first["cursor"], most_bytes=3 * (size + 20))
    assert [(item["id"], item["cursor"]) for item in second["items"]] == [
        (ids[3], 4), (ids[5], 6), (ids[1], 7)]
    assert second["more"] is True and second["cursor"] == 7
    third = chat.read(second["cursor"], most_bytes=3 * (size + 20))
    assert [(item["id"], item["state"]) for item in third["items"]] == [(ids[4], "done")]
    assert third["more"] is False and third["cursor"] == 8
    assert chat.read(8, most_bytes=10) == {"items": [], "cursor": 8, "more": False}
    # A cursor from another host, past this one's newest, finds nothing newer.
    assert chat.read(9_000, most_bytes=10) == {"items": [], "cursor": 8, "more": False}
    assert chat.read()["more"] is False and len(chat.read()["items"]) == 6


def test_an_item_alone_over_the_bound_is_carried_cut_and_the_read_goes_on():
    chat = Chat(lambda items, cursor: None)
    long = chat.add("message", role="agent", text="é" * 5_000)
    tool = chat.add("tool", title="Read", status="completed",
                    content=[{"type": "text", "text": "x" * 5_000}])
    after = chat.add("message", role="agent", text="short")
    first = chat.read(most_bytes=2_000)
    [item] = first["items"]
    assert item["id"] == long and item["cut"] is True and item["role"] == "agent"
    assert item["text"] == "é" * len(item["text"]) and 0 < len(item["text"]) < 5_000
    assert len(json.dumps(item, separators=(",", ":"))) < 2_000
    assert first["more"] is True and first["cursor"] == item["cursor"]
    second = chat.read(first["cursor"], most_bytes=2_000)
    item, last = second["items"]
    assert item["id"] == tool and item["cut"] is True and "content" not in item
    assert item["title"] == "Read" and item["status"] == "completed"
    assert last["id"] == after and "cut" not in last and second["more"] is False
    assert "cut" not in chat.read()["items"][0]

def test_a_self_started_turns_first_item_already_carries_its_turn(turns_env, tmp_path):
    with hosted(tmp_path, self_starting()) as (host, endpoint):
        time.sleep(0.002)
        for text in ("thinking ", "aloud"):
            host._update({"sessionUpdate": "agent_message_chunk",  # noqa: SLF001
                          "content": {"type": "text", "text": text}})
        turn = endpoint.ledger.open
        assert turn is not None
        changes = host.chat()["items"]
        assert [item["text"] for item in changes] == ["thinking aloud"]
        assert [item["turn_id"] for item in changes] == [turn.turn_id]
        assert host.release(turn.turn_id)


def test_parent_and_child_tool_calls_with_one_id_are_two_items(turns_env, tmp_path):
    with hosted(tmp_path, self_starting()) as (host, endpoint):
        time.sleep(0.002)
        host._update({"sessionUpdate": "tool_call", "toolCallId": "call-1",  # noqa: SLF001
                      "title": "List", "kind": "execute", "rawInput": {"command": "ls"}})
        host._update({"sessionUpdate": "tool_call", "toolCallId": "call-1",  # noqa: SLF001
                      "title": "Read"}, session_id="child-1")
        host._update({"sessionUpdate": "tool_call_update",  # noqa: SLF001
                      "toolCallId": "call-1", "status": "completed"})
        items = latest(host.chat())
        parent = items[f"tool:{host.session_id}:call-1"]
        child = items["tool:child-1:call-1"]
        assert parent["title"] == "List" and parent["status"] == "completed"
        assert parent["input"] == {"command": "ls"} and "agent_id" not in parent
        assert child["title"] == "Read" and child["agent_id"] == "child-1"
        assert "status" not in child
        turn = endpoint.ledger.open
        assert turn is not None and host.release(turn.turn_id)


def test_the_first_chat_read_replays_a_loaded_session_once(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      sessions=Sessions(resume=False, load=True, close=True))
    env = {**os.environ, "FAKE_ACP_REPLAY": "1", "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, profile, env=env, resume="saved-2") as (host, endpoint):
        assert endpoint.ledger.open is None
        feed = host.chat()
        assert [(item["role"], item["text"]) for item in feed["items"]] == [
            ("user", "asked"), ("agent", "replayed")]
        assert host.chat(feed["cursor"]) == {"items": [], "cursor": feed["cursor"],
                                             "more": False, "turn_self_started": False}
        assert host.chat()["items"] == feed["items"]
        loads = [frame for frame in logged(log) if frame.get("method") == "session/load"]
        assert len(loads) == 2
        assert endpoint.ledger.open is None and host.late_pieces == 0


def test_a_failed_replay_is_asked_again_on_the_next_read(turns_env, tmp_path):
    profile = replace(make_test_profile((sys.executable, str(FAKE))),
                      sessions=Sessions(resume=False, load=True, close=True))
    env = {**os.environ, "FAKE_ACP_REPLAY": "1", "FAKE_ACP_FAIL_LOAD": "2"}
    with hosted(tmp_path, profile, env=env, resume="saved-2") as (host, _):
        with pytest.raises(AcpError):
            host.chat()
        assert [item["text"] for item in host.chat()["items"]] == ["asked", "replayed"]


def test_a_resumed_session_is_never_replayed(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_REPLAY": "1", "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env, resume="saved-3") as (host, _):
        assert host.chat() == {"items": [], "cursor": 0, "more": False,
                               "turn_self_started": False}
        assert "session/load" not in [frame.get("method") for frame in logged(log)]


def test_a_delivery_is_queued_then_delivered_into_its_turn(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (host, endpoint):
        holding = endpoint.deliver("hold-me", by="page")
        until(lambda: log.exists() and "session/prompt" in log.read_text())
        waiting = endpoint.deliver("hello", by="page")
        item = latest(host.chat())[f"delivery:{waiting.id}"]
        assert (item["state"], item["role"], item["text"], item["by"]) == (
            "queued", "user", "hello", "page")
        assert host.cancel() == "sent"
        assert endpoint.wait(holding.id, "ended", 5).outcome == "aborted"
        assert endpoint.wait(waiting.id, "ended", 5).outcome == "answer"
        items = latest(host.chat())
        assert items[f"delivery:{holding.id}"]["state"] == "delivered"
        item = items[f"delivery:{waiting.id}"]
        assert item["state"] == "delivered" and item["turn_id"]
        assert any(one.get("event") == "cancel" for one in items.values())
        assert any(one.get("text") == "answer:hello" for one in items.values())


@pytest.mark.parametrize("space", ["", " ", "\t", "\n", "\u00a0", " \ufeff\t"])
def test_an_agents_leading_slash_reaches_acp_as_plain_text(turns_env, tmp_path, space):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    original = f"{space}/review notes"
    with hosted(tmp_path, env=env) as (host, endpoint):
        delivery = endpoint.deliver(original, by="comms")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        [prompt] = [frame for frame in logged(log)
                    if frame.get("method") == "session/prompt"]
        assert prompt["params"]["prompt"][0]["text"] == (
            f"Message from comms:\n\n{original}")
        item = latest(host.chat())[f"delivery:{delivery.id}"]
        assert item["text"] == original


def test_the_pages_leading_slash_stays_as_typed(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (_, endpoint):
        delivery = endpoint.deliver("/review notes", by="page")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        [prompt] = [frame for frame in logged(log)
                    if frame.get("method") == "session/prompt"]
        assert prompt["params"]["prompt"][0]["text"] == "/review notes"


@pytest.mark.parametrize("text", ["see /home/x/file", "/home/x/file is the log"])
def test_a_path_in_an_agents_message_arrives_whole(turns_env, tmp_path, text):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (_, endpoint):
        delivery = endpoint.deliver(text, by="agent\n\x00\u2028name")
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        [prompt] = [frame for frame in logged(log)
                    if frame.get("method") == "session/prompt"]
        sent = prompt["params"]["prompt"][0]["text"]
        expected = text if not text.startswith("/") else (
            f"Message from agentname:\n\n{text}")
        assert sent == expected


def prompts(log):
    return [[block["text"] for block in frame["params"]["prompt"]]
            for frame in logged(log) if frame.get("method") == "session/prompt"]


def test_a_held_text_and_a_stop_reason_reach_acp_as_plain_text(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    with hosted(tmp_path, env={**os.environ, "FAKE_ACP_LOG": str(log)}) as (host, endpoint):
        first = endpoint.deliver("hold-me", by="comms")
        until(lambda: prompts(log))
        held = endpoint.deliver("/held", by=None)
        reasons = iter(["/stopped"])
        host.endpoint.on_stop = lambda _facts: next(reasons, None)
        host.cancel()
        assert endpoint.wait(first.id, "ended", 5) is not None
        assert endpoint.wait(held.id, "ended", 5).outcome == "answer"
        sent = [texts[0] for texts in prompts(log)]
        assert sent == ["hold-me", "Message:\n\n/held", "Message:\n\n/stopped"]


def test_moxis_own_context_after_a_blank_text_is_never_a_command():
    from moxi_turns.acp.host import _prompt_texts

    assert _prompt_texts(" ", "page", ["/ctx"]) == [" ", "Message:\n\n/ctx"]
    assert _prompt_texts("/mine", "page", ["/ctx"]) == ["/mine", "\n\n/ctx"]
    assert _prompt_texts("/x", " \n", []) == ["Message:\n\n/x"]


def test_moxis_context_starts_after_a_blank_line_when_the_texts_are_joined():
    from moxi_turns.acp.host import _prompt_texts

    assert "".join(_prompt_texts("the log", "comms", ["one", "two"])) == "the log\n\none\n\ntwo"
    assert _prompt_texts("the log", "comms", []) == ["the log"]
    assert _prompt_texts("", None, ["one", "two"]) == ["", "one", "\n\ntwo"]


def test_moxis_context_never_joins_a_command_the_person_typed(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    with hosted(tmp_path, env={**os.environ, "FAKE_ACP_LOG": str(log)}) as (host, endpoint):
        host._first_prompt_context = "from moxi"  # noqa: SLF001
        for text in ("/review", "next"):
            assert endpoint.wait(endpoint.deliver(text, by="page").id, "ended", 5)
        assert prompts(log) == [["/review"], ["next", "\n\nfrom moxi"]]


def test_a_usage_reading_given_again_is_no_answer(turns_env, tmp_path):
    with hosted(tmp_path, env={**os.environ, "FAKE_ACP_SILENT": "usage"}) as (_, endpoint):
        ends = [endpoint.wait(endpoint.deliver("text", by="page").id, "ended", 5)
                for _ in range(2)]
        assert ends[0].outcome == "answer" and isinstance(ends[1], Lost)


def test_a_silent_prompt_is_told_before_a_stop_reason_is_sent(turns_env, tmp_path):
    env = {**os.environ, "FAKE_ACP_SILENT": "empty"}
    with hosted(tmp_path, env=env) as (host, endpoint):
        reasons = iter(["go on"])
        host.endpoint.on_stop = lambda _facts: next(reasons, None)
        ended = endpoint.wait(endpoint.deliver("text", by="comms").id, "ended", 5)
        assert isinstance(ended, Lost)


@pytest.mark.parametrize(("activity", "lost"), [
    ("empty", True),
    ("metadata", True),
    ("usage", False),
    ("response-usage", False),
])
def test_only_a_completely_silent_acp_turn_is_reported_to_its_sender(
        turns_env, tmp_path, activity, lost):
    env = {**os.environ, "FAKE_ACP_SILENT": activity}
    with hosted(tmp_path, env=env) as (_, endpoint):
        delivery = endpoint.deliver("ordinary text", by="comms")
        ended = endpoint.wait(delivery.id, "ended", 5)
        if lost:
            assert isinstance(ended, Lost)
            assert ended.reason == "the agent gave no answer to it"
            assert ended.delivery == delivery.id
        else:
            assert ended.outcome == "answer"


class ChatFake(FakeHarness):
    """A fake harness that keeps the delivery states turns projects for chat."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.states: list[tuple[str, str, str | None]] = []

    def chat_delivery(self, delivery, state, reason=None):
        self.states.append((delivery.id, state, reason))


def states_of(fake, delivery_id):
    return [(state, reason) for one, state, reason in fake.states if one == delivery_id]


def test_the_core_projects_queued_steered_held_and_failed(make_endpoint):
    fake = ChatFake(auto=False)
    ep, _ = make_endpoint(fake)
    first = ep.deliver("first")
    assert states_of(fake, first.id) == [("queued", None)]
    until(lambda: fake.submitted)
    fake.enter(fake.submitted[0])
    steered = ep.steer("more")
    until(lambda: states_of(fake, steered.id)[-1:] == [("steered", None)])
    assert states_of(fake, steered.id) == [("queued", None), ("steered", None)]
    ep.on_steer_held(steered.id)
    assert states_of(fake, steered.id)[-1] == ("held", None)
    fake.end_turn()
    until(lambda: len(fake.submitted) == 2)
    fake.enter(fake.submitted[1])
    fake.end_turn()
    idle = ep.steer("nobody listens")
    assert states_of(fake, idle.id) == [("failed", "idle")]


def test_standard_config_options_are_read_and_set(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (host, _):
        [model] = host.options()
        assert model["id"] == "model" and model["currentValue"] == "fast"
        assert "legacy" not in model
        assert host.option_set("model", "deep") is True
        assert host.options()[0]["currentValue"] == "deep"
        assert host.option_set("missing", "x") is False
        [sent] = [frame for frame in logged(log)
                  if frame.get("method") == "session/set_config_option"]
        assert sent["params"] == {"sessionId": host.session_id, "configId": "model",
                                  "value": "deep"}
        host._update({"sessionUpdate": "config_option_update",  # noqa: SLF001
                      "configOptions": [{"id": "effort", "currentValue": "low"}]})
        assert [row["id"] for row in host.options()] == ["effort"]


def test_clear_replaces_the_config_options_with_the_new_sessions_values(turns_env,
                                                                        tmp_path):
    env = {**os.environ, "FAKE_ACP_OPTIONS": "both"}
    with hosted(tmp_path, env=env) as (host, _):
        assert host.option_set("mode", "code") is True
        assert host.options()[1]["currentValue"] == "code"
        host.command(CommandRequest("clear-options", "clear"))
        assert host.options()[1]["currentValue"] == "ask"


@pytest.mark.parametrize(("clear_kind", "expected"), [
    ("none", []),
    ("config", [("model", "deep")]),
    ("legacy", [("mode", "ask")]),
    ("both", [("model", "deep"), ("mode", "ask")]),
])
def test_clear_remembers_only_what_the_replacement_session_offers(
        turns_env, tmp_path, clear_kind, expected):
    env = {**os.environ, "FAKE_ACP_OPTIONS": "both",
           "FAKE_ACP_CLEAR_OPTIONS": clear_kind}
    with hosted(tmp_path, env=env) as (host, _):
        assert [(row["id"], row["currentValue"]) for row in host.options()] == [
            ("model", "fast"), ("mode", "ask")]
        assert host.option_set("model", "deep") is True
        assert host.option_set("mode", "code") is True
        host.command(CommandRequest("clear-options", "clear"))
        assert [(row["id"], row["currentValue"]) for row in host.options()] == expected


# -- the launch's model --------------------------------------------------------------------

def model_sets(log: Path) -> list[object]:
    return [frame["params"]["value"] for frame in logged(log)
            if frame.get("method") == "session/set_config_option"
            and frame["params"]["configId"] == "model"]


def test_the_launchs_model_is_set_and_read_back_before_any_prompt(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1",
           "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env, model="deep") as (host, endpoint):
        assert host.options()[0]["currentValue"] == "deep"
        assert endpoint.wait(endpoint.deliver("hello", by="test").id, "ended", LIVE_S)
        methods = [frame.get("method") for frame in logged(log) if frame.get("method")]
        assert methods.index("session/set_config_option") < methods.index("session/prompt")


@pytest.mark.parametrize(("env", "said"), [
    ({"FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1", "model": "nosuch"},
     "Test ACP doesn't offer the model 'nosuch' here; it offers fast, deep; "
     "type --model, or --leave-out model"),
    ({"model": "deep"}, "Test ACP offers no choice of model here; type --model"),
    ({"FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "keep", "model": "deep"},
     "Test ACP did not take the model 'deep'; it has 'fast'"),
    ({"FAKE_ACP_OPTIONS": "config", "model": "deep"},
     "Test ACP did not read the model 'deep' back after setting it"),
])
def test_a_model_that_is_not_read_back_fails_the_launch_before_any_prompt(
        turns_env, tmp_path, env, said):
    log = tmp_path / "agent.jsonl"
    given = {key: value for key, value in env.items() if key != "model"}
    with pytest.raises(ValueError, match=re.escape(said)):
        launch_test_host(cwd=tmp_path, env={**os.environ, **given, "FAKE_ACP_LOG": str(log)},
                         model=env["model"])
    assert "session/prompt" not in [frame.get("method") for frame in logged(log)]
    # An unlisted name is refused before the call.
    assert model_sets(log) == ([] if env["model"] == "nosuch" or "FAKE_ACP_OPTIONS" not in env
                               else ["deep"])


def test_an_update_after_the_answer_that_names_the_model_before_is_late(turns_env,
                                                                        tmp_path):
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1"}
    with hosted(tmp_path, env=env, model="deep") as (host, _):
        def told(value):
            host._update({"sessionUpdate": "config_option_update",  # noqa: SLF001
                          "configOptions": [{"id": "model", "category": "model",
                                             "currentValue": value}]})
            return host.options()[0]["currentValue"]

        assert told("fast") == "deep"
        assert told("fast") == "deep"
        assert told("third") == "third"
        assert told("fast") == "fast"


def told_model(host, value):
    """The model the host shows after an update from the harness that names `value`."""
    host._update({"sessionUpdate": "config_option_update",  # noqa: SLF001 -- seam test
                  "configOptions": [{"id": "model", "category": "model",
                                     "currentValue": value}]})
    return next(row["currentValue"] for row in host.options() if row["id"] == "model")


def finish_held(host):
    """Answer the prompt the fake agent holds, and wait for its turn to end in the host."""
    host._call("test/finish", {})  # noqa: SLF001 -- seam test
    until(lambda: host._turn_id is None)  # noqa: SLF001 -- seam test


def test_an_answer_to_another_set_naming_the_model_before_is_taken_and_kept(turns_env,
                                                                             tmp_path):
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1",
           "FAKE_ACP_EFFORT": "fast"}
    with hosted(tmp_path, env=env, model="deep") as (host, _):
        assert host.option_set("effort", "high") is True
        assert [(row["id"], row["currentValue"]) for row in host.options()] == [
            ("model", "fast"), ("effort", "high")]
        assert told_model(host, "fast") == "fast"


def test_the_model_before_is_held_back_until_the_first_turn_after_the_set_ends(
        turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1",
           "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env, model="deep") as (host, endpoint):
        assert told_model(host, "fast") == "deep"
        assert told_model(host, "fast") == "deep"
        endpoint.deliver("hold-me", by="test")
        until(lambda: "hold-me" in log.read_text(encoding="utf-8"))
        assert told_model(host, "fast") == "deep"
        assert told_model(host, "fast") == "deep"
        finish_held(host)
        assert told_model(host, "fast") == "fast"


def test_a_turn_open_at_the_set_does_not_end_the_guard(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1",
           "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (host, endpoint):
        endpoint.deliver("hold-me", by="test")
        until(lambda: "hold-me" in log.read_text(encoding="utf-8"))
        assert host.option_set("model", "deep") is True
        finish_held(host)
        assert told_model(host, "fast") == "deep"
        after = endpoint.deliver("hello", by="test")
        assert endpoint.wait(after.id, "ended", LIVE_S).outcome == "answer"
        assert told_model(host, "fast") == "fast"


def test_a_pick_in_the_chat_outlives_a_clear_and_a_lost_model_says_so(turns_env,
                                                                      tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config", "FAKE_ACP_SET_READS": "1",
           "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env, model="deep") as (host, _):
        assert host.option_set("model", "fast") is True
        host.command(CommandRequest("clear-pick", "clear"))
        assert model_sets(log) == ["deep", "fast", "fast"]
    log.unlink()
    env = {**env, "FAKE_ACP_CLEAR_OPTIONS": "none"}
    with hosted(tmp_path, env=env, model="deep") as (host, endpoint):
        host.command(CommandRequest("clear-lost", "clear"))
        assert host.session_id is not None and not endpoint.is_gone
        said = [item.get("text") for item in host.chat()["items"]
                if item.get("event") == "option"]
        assert said == ["Test ACP offers no choice of model here"]


def test_legacy_modes_read_as_one_mode_option_and_set_by_set_mode(turns_env, tmp_path):
    log = tmp_path / "agent.jsonl"
    env = {**os.environ, "FAKE_ACP_OPTIONS": "legacy", "FAKE_ACP_LOG": str(log)}
    with hosted(tmp_path, env=env) as (host, _):
        [mode] = host.options()
        assert mode == {"id": "mode", "name": "Mode", "category": "mode",
                        "currentValue": "ask", "legacy": True,
                        "options": [{"id": "ask", "name": "Ask"},
                                    {"id": "code", "name": "Code"}]}
        assert host.option_set("mode", "code") is True
        assert host.options()[0]["currentValue"] == "code"
        [sent] = [frame for frame in logged(log)
                  if frame.get("method") == "session/set_mode"]
        assert sent["params"] == {"sessionId": host.session_id, "modeId": "code"}
        methods = [frame.get("method") for frame in logged(log)]
        assert "session/set_config_option" not in methods


def test_an_idle_cancel_leaves_an_open_interaction_alone(turns_env, tmp_path):
    with hosted(tmp_path) as (host, endpoint):
        delivery = endpoint.deliver("ask-permission", by="test")
        record = until(lambda: next(iter(endpoint.interactions()), None))
        with host._lock:  # noqa: SLF001 -- seam: the turn reads as closed
            turn_id, host._turn_id = host._turn_id, None  # noqa: SLF001
        assert host.cancel() == "refused"
        assert [row["interaction"] for row in endpoint.interactions()] == [
            record["interaction"]]
        with host._lock:  # noqa: SLF001
            host._turn_id = turn_id  # noqa: SLF001
        assert endpoint.answer_interaction(record["interaction"], {"option": "once"})
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        item = latest(host.chat())[f"interaction:{record['interaction']}"]
        assert item["state"] == "closed" and item["interaction"]["how"] == "answered"


# -- the socket ----------------------------------------------------------------------------

def test_the_socket_client_reads_chat_options_cancel_and_turn_end(turns_env, tmp_path):
    env = {**os.environ, "FAKE_ACP_OPTIONS": "config"}
    with hosted(tmp_path, self_starting(), env=env) as (host, endpoint):
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        assert {"cancel", "chat", "options", "turn-end"} <= set(session.capabilities)
        assert session.chat() == {"items": [], "cursor": 0, "more": False,
                                  "turn_self_started": False}
        with pytest.raises(ValueError):
            session.chat(-1)
        assert [row["id"] for row in session.options()] == ["model"]
        assert session.option_set("model", "deep") is True
        assert session.option_set("missing", 1) is False
        assert session.cancel() == "refused"
        assert session.turn_end("no-such-turn") is False
        time.sleep(0.002)
        host._update({"sessionUpdate": "agent_thought_chunk",  # noqa: SLF001
                      "content": {"type": "text", "text": "background"}})
        turn = endpoint.ledger.open
        assert turn is not None
        feed = session.chat()
        [item] = feed["items"]
        assert item["kind"] == "thought" and item["collapsed"] is True
        assert feed["turn_self_started"] is True
        assert session.chat(feed["cursor"])["items"] == []
        assert session.turn_end(turn.turn_id) is True
        assert endpoint.ledger.open is None
        session.close()


def test_a_chat_over_one_socket_line_reads_on_in_pages(turns_env, tmp_path):
    with hosted(tmp_path) as (host, endpoint):
        for _ in range(7_500):
            host._update({"sessionUpdate": "agent_message_chunk",  # noqa: SLF001
                          "content": {"type": "text", "text": "abcdefgh"}})
        session = Session(endpoint.address, endpoint.session(), endpoint_dir=endpoint.dir)
        [answer] = session.chat()["items"]
        assert answer["text"] == "abcdefgh" * 7_500
        ids = [host._chat.add("message", role="agent", text=f"{n}" * 500_000)  # noqa: SLF001
               for n in range(12)]
        seen: list[tuple[str, int]] = []
        since, pages = answer["cursor"], 0
        while True:
            feed = session.chat(since)
            pages += 1
            seen += [(item["id"], item["cursor"]) for item in feed["items"]]
            if pages == 1:
                # Between two reads: one item read already and one not yet read change.
                host._chat.change(ids[0], state="done")  # noqa: SLF001
                host._chat.change(ids[-1], state="done")  # noqa: SLF001
            if not feed["more"]:
                break
            assert feed["cursor"] == seen[-1][1]
            since = feed["cursor"]
        assert pages >= 2
        assert [cursor for _, cursor in seen] == sorted({cursor for _, cursor in seen})
        assert {item_id for item_id, _ in seen} == set(ids)
        assert [item_id for item_id, _ in seen].count(ids[-1]) == 1
        assert [item_id for item_id, _ in seen][-2:] in ([ids[0], ids[-1]], [ids[-1], ids[0]])
        assert feed["cursor"] == host._chat.read()["cursor"]  # noqa: SLF001
        session.close()


# -- the page reader -----------------------------------------------------------------------

@pytest.fixture
def page_reader(monkeypatch):
    monkeypatch.setattr(pagereader, "_claude_reach", lambda: "start")
    monkeypatch.setattr(pagereader, "_typed_name", lambda pid, session_id: None)
    one = pagereader.Reader(rescan_s=0.1)
    one.start()
    yield one
    one.stop()


def test_the_reader_keeps_interactions_and_an_open_chat_over_its_watch(
        turns_env, tmp_path, page_reader):
    with hosted(tmp_path) as (host, endpoint):
        until(lambda: page_reader.value()["sessions"])
        assert page_reader.chats() == []
        assert page_reader.open_chat("no-such-session") == {
            "session": "no-such-session", "items": [], "cursor": 0,
            "turn_self_started": False}
        opened = page_reader.open_chat(host.session_id)
        assert opened == {"session": host.session_id, "items": [], "cursor": 0,
                          "turn_self_started": False}
        delivery = endpoint.deliver("ask-permission", by="page")
        [row] = until(page_reader.interactions)
        assert row["kind"] == "permission" and row["session_id"] == host.session_id
        assert endpoint.answer_interaction(row["interaction"], {"option": "once"})
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        until(lambda: not page_reader.interactions())

        chat = until(lambda: answered(page_reader, host, delivery.id, row["interaction"]))
        assert chat["session"] == host.session_id
        later = page_reader.open_chat(host.session_id, chat["cursor"])
        assert later == {"session": host.session_id, "items": [], "cursor": chat["cursor"],
                         "turn_self_started": False}


def test_an_open_chat_keeps_what_changed_before_the_readers_watch_began(
        turns_env, tmp_path, page_reader, monkeypatch):
    asked = threading.Event()
    watching = pagereader._Held._watching  # noqa: SLF001

    def late(held):
        asked.wait(LIVE_S)
        watching(held)

    monkeypatch.setattr(pagereader._Held, "_watching", late)  # noqa: SLF001
    with hosted(tmp_path) as (host, endpoint):
        until(lambda: page_reader.value()["sessions"])
        page_reader.open_chat(host.session_id)
        delivery = endpoint.deliver("ask-permission", by="page")
        until(lambda: any(item["kind"] == "interaction" for item in host.chat()["items"]))
        asked.set()
        [row] = until(page_reader.interactions)
        assert endpoint.answer_interaction(row["interaction"], {"option": "once"})
        assert endpoint.wait(delivery.id, "ended", 5).outcome == "answer"
        until(lambda: answered(page_reader, host, delivery.id, row["interaction"]))


def test_the_reader_opens_a_chat_over_one_socket_line_whole(turns_env, tmp_path,
                                                             page_reader):
    with hosted(tmp_path) as (host, endpoint):
        until(lambda: page_reader.value()["sessions"])
        ids = [host._chat.add("message", role="agent", text=f"{n}" * 500_000)  # noqa: SLF001
               for n in range(12)]
        opened = page_reader.open_chat(host.session_id)
        assert [item["id"] for item in opened["items"]] == ids
        assert opened["cursor"] == 12


def test_a_late_read_never_sets_an_open_chats_item_back(turns_env, tmp_path, page_reader):
    with hosted(tmp_path) as (host, _):
        until(lambda: page_reader.value()["sessions"])
        page_reader.open_chat(host.session_id)
        [held] = page_reader._held.values()  # noqa: SLF001
        older = {"id": "tool:a", "kind": "tool", "status": "in_progress", "cursor": 3}
        newer = {**older, "status": "completed", "cursor": 5}
        for first, second in ((older, newer), (newer, older)):
            held.chat.clear()
            page_reader._on_chat(held, (first,), first["cursor"])  # noqa: SLF001
            page_reader._on_chat(held, (second,), second["cursor"])  # noqa: SLF001
            [chat] = page_reader.chats()
            assert (chat["items"], chat["cursor"]) == ([newer], 5)


def answered(reader, host, delivery_id, interaction):
    """The reader's one open chat, once it holds the delivery, the interaction and the
    agent's answer to it, at the host's cursor; else None."""
    [chat] = reader.chats()
    ids = {item["id"] for item in chat["items"]}
    texts = [str(item.get("text") or "") for item in chat["items"]]
    if (f"delivery:{delivery_id}" in ids and f"interaction:{interaction}" in ids
            and any(text.startswith("interaction:") for text in texts)
            and chat["cursor"] == host.chat()["cursor"]):
        return chat
    return None


# -- the page handlers ---------------------------------------------------------------------

class Handed:
    def __init__(self, delivery_id, started=None):
        self.id = delivery_id
        self.started = started

    def wait_started(self, timeout):
        if self.started is None:
            raise TimeoutError
        return self.started


class DelayedHanded(Handed):
    def __init__(self, delivery_id):
        super().__init__(delivery_id)
        self.settled = threading.Event()

    def settle(self, started):
        self.started = started
        self.settled.set()

    def wait_started(self, timeout):
        if timeout == 0:
            raise TimeoutError
        assert self.settled.wait(5)
        return self.started


class Found:
    def __init__(self, *, turn_open=True, steered=None):
        self.capabilities = frozenset({"deliver", "steer"})
        self.turn_open = turn_open
        self.steered = steered
        self.calls: list[tuple[str, str]] = []
        self.closed = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        self.closed += 1

    def facts(self):
        return SimpleNamespace(turn_open=self.turn_open)

    def steer(self, text, *, by):
        self.calls.append(("steer", text))
        return self.steered

    def deliver(self, text, *, by):
        self.calls.append(("deliver", text))
        return Handed("d-next")


def send_with(monkeypatch, found):
    monkeypatch.setattr(pagehandlers, "_session", lambda session_id: found)
    return pagehandlers.send(SimpleNamespace(body={"session": "s-1", "text": "hi"}))


def test_send_falls_back_to_a_delivery_when_the_turn_ended_before_the_steer(monkeypatch):
    found = Found(steered=Handed("d-steer", Refused("idle", "d-steer")))
    assert send_with(monkeypatch, found) == {"delivery": "d-next", "state": "queued"}
    assert found.calls == [("steer", "hi"), ("deliver", "hi")]


def test_send_falls_back_when_the_steer_is_refused_idle_after_the_answer(monkeypatch):
    steered = DelayedHanded("d-steer")
    found = Found(steered=steered)
    assert send_with(monkeypatch, found) == {"delivery": "d-steer", "state": "queued"}
    assert found.calls == [("steer", "hi")]
    steered.settle(Refused("idle", "d-steer"))
    until(lambda: found.calls == [("steer", "hi"), ("deliver", "hi")])
    until(lambda: found.closed == 1)


def test_send_steers_an_open_turn_and_reports_other_refusals(monkeypatch):
    found = Found(steered=Handed("d-steer", SimpleNamespace()))
    assert send_with(monkeypatch, found) == {"delivery": "d-steer", "state": "steered"}
    refused = Found(steered=Handed("d-steer", Refused("draft", "d-steer")))
    assert send_with(monkeypatch, refused) == {"delivery": "d-steer", "state": "failed"}
    waiting = Found(steered=Handed("d-steer"))
    assert send_with(monkeypatch, waiting) == {"delivery": "d-steer", "state": "queued"}
    assert refused.calls == [("steer", "hi")]


def test_send_delivers_to_an_idle_session(monkeypatch):
    found = Found(turn_open=False)
    assert send_with(monkeypatch, found) == {"delivery": "d-next", "state": "queued"}
    assert found.calls == [("deliver", "hi")]


def test_a_phone_answer_takes_the_first_answer_and_repeats_its_key(monkeypatch):
    answered = []

    def take_answer(call):
        answered.append(call.key)
        return {"taken": len(answered) == 1}

    monkeypatch.setattr(pagehandlers, "_take_answer", take_answer)
    monkeypatch.setattr(pagehandlers, "_answer_jobs", OrderedDict())
    first = pagehandlers.answer_phone(SimpleNamespace(key="k1", body={}))
    again = pagehandlers.answer_phone(SimpleNamespace(key="k1", body={}))
    assert first.status_path == again.status_path == "/api/answer-status?job=k1"
    assert answered == ["k1"]
    status = pagehandlers.answer_status(SimpleNamespace(query={"job": "k1"}))
    assert status == {"taken": True}
    other = pagehandlers.answer_phone(SimpleNamespace(key="k2", body={}))
    assert other.status_path == "/api/answer-status?job=k2"
    assert pagehandlers.answer_status(SimpleNamespace(query={"job": "k2"})) == {
        "taken": False}
    assert pagehandlers.answer_status(SimpleNamespace(query={"job": "k3"})) == {
        "taken": None}


def test_a_desk_answer_replays_the_first_result_for_its_key(monkeypatch):
    answered = []

    def take_answer(call):
        answered.append(dict(call.body))
        return {"taken": True}

    monkeypatch.setattr(pagehandlers, "_take_answer", take_answer)
    monkeypatch.setattr(pagehandlers, "_answer_jobs", OrderedDict())
    call = SimpleNamespace(key="desk-key", body={"session": "s", "interaction": "i"})
    assert pagehandlers.answer(call) == {"taken": True}
    assert pagehandlers.answer(call) == {"taken": True}
    assert answered == [{"session": "s", "interaction": "i"}]
    changed = SimpleNamespace(key="desk-key",
                              body={"session": "s", "interaction": "other"})
    with pytest.raises(pagehandlers.lb.Refused,
                       match="Idempotency-Key was used for another request"):
        pagehandlers.answer(changed)


RECORD = {
    "interaction": "i-1", "session_id": "s-1", "agent_id": 7, "kind": "permission",
    "title": "Run a command", "turn_id": "t-1", "opened_at": 5, "closed_at": None,
    "detail": {"title": "Run", "kind": "execute",
               "locations": [{"path": "/tmp/a", "line": 3}, {"line": 4}, "junk"],
               "rawInput": {"command": "ls", "b": 1}},
    "options": [{"option": "once", "name": "Allow once", "kind": "allow_once"}, "junk"],
    "schema": {"type": "object"},
}


def test_an_interaction_row_encodes_input_and_schema_and_keeps_paths():
    row = pagehandlers._interaction_row(RECORD)  # noqa: SLF001
    assert row == {
        "interaction": "i-1", "session_id": "s-1", "agent_id": None, "kind": "permission",
        "title": pagehandlers.CALL_WORDS["execute"],
        "detail": {"title": "Run", "kind": "execute", "locations": [{"path": "/tmp/a"}],
                   "rawInput": '{"b": 1, "command": "ls"}'},
        "options": [{"option": "once", "name": "Allow once", "kind": "allow_once"}],
        "schema": '{"type": "object"}', "turn_id": "t-1", "opened_at": 5.0,
        "closed_at": None, "how": None, "by": None}
    bare = pagehandlers._interaction_row({})  # noqa: SLF001
    assert bare["kind"] == "question" and bare["schema"] is None
    assert bare["detail"] == {"title": None, "kind": None, "locations": [],
                              "rawInput": None}


def test_a_chat_item_encodes_input_content_and_plan_and_keeps_paths():
    item = pagehandlers._chat_item({  # noqa: SLF001
        "id": "tool:s-1:c", "cursor": 4, "kind": "tool", "at": 2, "title": "Edit",
        "status": 3, "input": {"path": "x"}, "content": [{"type": "diff"}],
        "plan": [{"content": "step"}],
        "locations": [{"path": "/tmp/b"}, {"path": 1}], "interaction": RECORD,
        "collapsed": "yes"})
    assert item["id"] == "tool:s-1:c" and item["cursor"] == 4 and item["at"] == 2.0
    assert item["title"] == "Edit" and item["status"] is None and item["text"] is None
    assert item["input"] == '{"path": "x"}'
    assert (item["content"], item["whole_content"]) == ("[]", '[{"type": "diff"}]')
    assert item["plan"] == '[{"content": "step"}]'
    assert item["locations"] == [{"path": "/tmp/b"}]
    assert item["interaction"]["detail"]["rawInput"] == '{"b": 1, "command": "ls"}'
    assert item["collapsed"] is None
    bare = pagehandlers._chat_item({})  # noqa: SLF001
    assert bare["kind"] == "message" and bare["interaction"] is None
    assert bare["input"] is bare["content"] is bare["plan"] is None


@pytest.mark.parametrize(("title", "detail", "row_title", "row_named"), [
    ("ls", {"title": "ls", "kind": "execute"}, "Run a command", "ls"),
    ("permission", {"kind": "read"}, "Read", "permission"),
    ("ls", {"title": None, "kind": "made-up"}, "Use a tool", "ls"),
])
def test_a_permissions_own_title_is_only_in_its_detail(title, detail, row_title, row_named):
    row = pagehandlers._interaction_row(  # noqa: SLF001
        {"kind": "permission", "title": title, "detail": detail})
    assert (row["title"], row["detail"]["title"]) == (row_title, row_named)


def test_a_questions_title_holds_its_details_title_too():
    row = pagehandlers._interaction_row(  # noqa: SLF001
        {"kind": "question", "title": "Which one?", "detail": {"title": "Asked by tickets"}})
    assert (row["title"], row["detail"]["title"]) == (
        "Asked by tickets: Which one?", "Asked by tickets")


TEXT = {"type": "content", "content": {"type": "text", "text": "said"}}
DIFF = {"type": "diff", "path": "a", "oldText": "b", "newText": "c"}


@pytest.mark.parametrize(("item", "content", "whole"), [
    ({"status": "completed", "content": [TEXT]}, [TEXT], None),
    ({"status": "completed", "content": [TEXT, DIFF]}, [TEXT], [TEXT, DIFF]),
    ({"status": "in_progress", "content": [{"type": "terminal", "terminalId": "t"}]}, [],
     [{"type": "terminal", "terminalId": "t"}]),
    ({"status": "pending", "content": [TEXT]}, [], [TEXT]),
    ({"content": [TEXT]}, [], [TEXT]),
    ({"status": "completed", "content_ran": False, "content": [TEXT]}, [], [TEXT]),
    ({"status": "unknown", "content_ran": True, "content": [TEXT]}, [TEXT], None),
    ({"status": "completed", "content": "said"}, [], "said"),
])
def test_only_output_text_is_in_a_tool_rows_content(item, content, whole):
    row = pagehandlers._chat_item({"kind": "tool", **item})  # noqa: SLF001
    assert json.loads(row["content"]) == content
    assert (row["whole_content"] and json.loads(row["whole_content"])) == whole


def test_a_chat_row_says_whether_its_open_turn_is_self_started():
    row = pagehandlers._chat_row({"session": "s-1", "items": [], "cursor": 3,  # noqa: SLF001
                                  "turn_self_started": True})
    assert row == {"session": "s-1", "items": [], "cursor": 3, "turn_self_started": True}
    assert pagehandlers._chat_row(  # noqa: SLF001
        {"session": "s-1", "items": [], "cursor": 3})["turn_self_started"] is False
