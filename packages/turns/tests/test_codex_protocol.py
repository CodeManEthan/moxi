"""The socket-free part of the Codex app-server protocol."""

import pytest

from moxi_turns import codex_protocol as proto


def test_the_two_steer_refusals_are_typed():
    idle = proto.classify_error(
        {"code": -32600, "message": "no active turn to steer"}
    )
    assert isinstance(idle, proto.NoActiveTurn)

    mismatch = proto.classify_error({
        "code": -32600,
        "message": "expected active turn id `old` but found `live`",
    })
    assert isinstance(mismatch, proto.ActiveTurnMismatch)
    assert (mismatch.expected, mismatch.found) == ("old", "live")

    with pytest.raises(proto.CodexError):
        raise proto.classify_error({"code": -32600, "message": "Not initialized"})


def test_steer_uses_the_zero_id_as_its_idle_probe():
    assert proto.steer_params("thread-1", None, "hello") == {
        "threadId": "thread-1",
        "expectedTurnId": proto.ZERO_TURN_ID,
        "input": [{"type": "text", "text": "hello"}],
    }


def test_active_turn_discovery_ignores_terminal_turns():
    result = {"data": [
        {"id": "done", "status": "completed"},
        {"id": "live", "status": "inProgress"},
    ]}
    assert proto.active_turn_id(result) == "live"
    assert proto.active_turn_id({"data": result["data"][:1]}) is None


def test_thread_start_carries_only_the_inputs_the_launch_api_owns():
    assert proto.start_thread_params("/work", "be concise") == {
        "cwd": "/work",
        "approvalPolicy": "never",
        "developerInstructions": "be concise",
    }
    assert proto.start_thread_params("/work", source=proto.SOURCE_CLEAR) == {
        "cwd": "/work", "approvalPolicy": "never", "sessionStartSource": "clear",
    }
    assert proto.unsubscribe_params("thread-1") == {"threadId": "thread-1"}
    assert proto.resume_params("thread-1") == {
        "threadId": "thread-1", "excludeTurns": True, "approvalPolicy": "never",
    }


def test_thread_loads_carry_the_callers_options_without_rewriting_them():
    options = {"model": "sample", "sandbox": "workspace-write",
               "config": {"agents.enabled": False}}
    assert proto.start_thread_params("/work", "rules", options) == {
        **options, "cwd": "/work", "approvalPolicy": "never",
        "developerInstructions": "rules",
    }
    assert proto.resume_params("thread-1", "rules", options) == {
        **options, "threadId": "thread-1", "excludeTurns": True,
        "approvalPolicy": "never", "developerInstructions": "rules",
    }


def test_the_terminal_list_reads_process_ids_and_refuses_any_other_shape():
    assert proto.terminal_ids({"data": [{"processId": "7"}, {"processId": 8}]}) == ["7", "8"]
    assert proto.terminal_ids({"data": []}) == []
    for bad in ({}, {"data": None}, {"data": [{}]}, {"data": [{"processId": True}]}, []):
        with pytest.raises(ValueError):
            proto.terminal_ids(bad)


def test_only_method_not_found_reads_as_a_missing_method():
    assert proto.method_missing(proto.classify_error({"code": -32601, "message": "x"}))
    assert not proto.method_missing(proto.classify_error({"code": -32603, "message": "x"}))
    assert not proto.method_missing(proto.NoReply("timed out"))


def test_collab_notices_name_each_agent_with_its_status_and_sender():
    item = {"type": "collabAgentToolCall", "senderThreadId": "main",
            "receiverThreadIds": ["a", "b"],
            "agentsStates": {"b": {"status": "running"}, "c": {"status": "completed"}}}
    assert proto.collab_notices(item) == [("a", None, "main"), ("b", "running", "main"),
                                          ("c", "completed", "main")]
    assert proto.collab_notices({"type": "agentMessage"}) == []
    assert proto.collab_state("errored") == ("failed", True)
    assert proto.collab_state("new-word") == ("unknown", None)


def test_a_thread_read_of_another_shape_raises_never_reads_empty():
    ok = {"thread": {"turns": [{"items": [1, 2]}, {"items": [3]}]}}
    assert proto.thread_items(ok) == [1, 2, 3]
    for bad in ({}, {"thread": {}}, {"thread": {"turns": [{"id": "t"}]}}):
        with pytest.raises(ValueError):
            proto.thread_items(bad)


def test_a_turn_start_carries_the_sound_file_by_its_path_after_the_text():
    assert proto.start_params("t", "hi") == {"threadId": "t",
                                             "input": [{"type": "text", "text": "hi"}]}
    assert proto.start_params("t", "hi", "/a/said.wav")["input"] == [
        {"type": "text", "text": "hi"}, {"type": "localAudio", "path": "/a/said.wav"}]


def test_a_model_list_page_says_which_models_take_sound():
    page = {"data": [
        {"id": "ear", "model": "ear-model", "inputModalities": ["text", "audio"]},
        {"id": "eye", "model": "eye", "inputModalities": ["text", "image"]},
        {"id": "old", "model": "old"},
        "not a model",
    ], "nextCursor": "c2"}
    assert proto.model_page(page) == ({"ear": True, "ear-model": True, "eye": False,
                                       "old": False}, "c2")
    assert proto.model_page({"data": []}) == ({}, None)
    assert proto.models_params() == {} and proto.models_params("c2") == {"cursor": "c2"}
    for bad in (None, {}, {"data": "x"}):
        with pytest.raises(ValueError):
            proto.model_page(bad)


def test_the_model_is_read_from_a_load_answer_and_from_each_notice():
    assert proto.load_model({"thread": {}, "model": "m"}) == "m"
    assert proto.load_model({"thread": {}}) is None
    assert proto.notice_model("model/rerouted", {"fromModel": "a", "toModel": "b"}) == "b"
    settings = {"approvalPolicy": "never", "approvalsReviewer": "user",
                "collaborationMode": {"mode": "default", "settings": {"model": "c"}},
                "cwd": "/w", "model": "c", "modelProvider": "openai",
                "sandboxPolicy": {"type": "workspaceWrite"}}
    assert proto.notice_model("thread/settings/updated",
                              {"threadId": "t", "threadSettings": settings}) == "c"
    # Codex names the model under `threadSettings` alone: no other place is read.
    for elsewhere in ({"threadId": "t", "model": "d"},
                      {"threadId": "t", "settings": {"model": "d"}},
                      {"threadId": "t", "threadSettings": {}},
                      {"threadId": "t", "threadSettings": "d"}):
        assert proto.notice_model("thread/settings/updated", elsewhere) is None
    assert proto.notice_model("turn/started", {"model": "e"}) is None
