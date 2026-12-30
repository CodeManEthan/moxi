"""The OpenCode 2 stand-in (`fake_opencode_2`) speaks as OpenCode 2.7.0 does: every
answer, event and request body it meets holds the shapes 2.7.0's own description gives,
whose cut lies beside it (`opencode_2_openapi.json`)."""

from __future__ import annotations

import json
import re
import time

import pytest

from fake_opencode_2 import DESCRIPTION, FakeOpenCode2, description, faults, openapi
from moxi_dev.testing import PROC_WAIT_S
from moxi_turns.opencode_server import Http
from moxi_turns.opencode_wire import FEATURE_ROUTES, NEEDED_EVENTS, NEEDED_ROUTES
from moxi_turns.opencode_wire import Wire2, check_openapi


def until(fn, timeout=PROC_WAIT_S):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = fn()
        if found:
            return found
        time.sleep(0.02)
    return fn()


def test_the_cut_is_2_7_0s_and_lacks_nothing_the_host_needs():
    doc = description()
    assert doc["info"]["version"] == "2.7.0"
    assert check_openapi(doc) == ([], [])
    for _name, method, path in (*NEEDED_ROUTES, *FEATURE_ROUTES):
        assert method.lower() in doc["paths"][path]
    for name in NEEDED_EVENTS:
        assert name in doc["components"]["schemas"]
    for _reason, _feature, path in Wire2.open_asks("{sessionID}"):
        assert "get" in doc["paths"][path]


def test_the_cut_names_no_machine():
    text = DESCRIPTION.read_text(encoding="utf-8")
    assert not re.search(r"/home/|/Users/|[A-Z]:\\\\", text)
    assert openapi() == json.loads(text)


@pytest.mark.parametrize(("value", "schema", "found"), [
    ({"a": 1}, {"type": "object", "properties": {"a": {"type": "string"}}},
     [".a: 1 is not string"]),
    ({}, {"type": "object", "required": ["a"]}, [".a: missing"]),
    ({"b": 1}, {"type": "object", "properties": {}, "additionalProperties": False},
     [".b: not in the description"]),
    ("x", {"type": "string", "enum": ["y"]}, [".: 'x' not one of ['y']"]),
    ("ses_1", {"type": "string", "pattern": "^msg_"},
     [".: 'ses_1' does not match ^msg_"]),
    (True, {"type": "integer"}, [".: True is not integer"]),
    ([1, "a"], {"type": "array", "items": {"type": "integer"}},
     ["[1]: 'a' is not integer"]),
    ("a", {"anyOf": [{"type": "integer"}, {"type": "string"}]}, []),
    ({"x": {"type": "running"}},
     {"type": "object", "patternProperties": {"^x": {"$ref": "#/components/schemas/A"}},
      "additionalProperties": False}, []),
])
def test_the_shape_check_reads_what_the_description_uses(value, schema, found):
    doc = {"components": {"schemas": {"A": {"type": "object", "properties": {
        "type": {"type": "string", "enum": ["running"]}}}}}}
    assert faults(value, schema, doc) == found


def test_an_event_in_opencode_1s_frame_is_off_the_description():
    doc = description()
    old = {"type": "session.inbox.delivered",
           "properties": {"sessionID": "ses_1", "id": "msg_1"}}
    found = faults(old, doc["components"]["schemas"]["session.inbox.delivered"], doc,
                   "event")
    assert "event.properties: not in the description" in found
    assert "event.data: missing" in found


@pytest.fixture
def fake():
    made = FakeOpenCode2(auto=False).start()
    yield made
    made.stop()


def test_every_answer_and_event_of_the_stand_in_holds_2_7_0s_shapes(fake):
    http = Http(fake.url, fake.password)
    assert http.json("GET", "/api/info")[0] == 200
    assert http.json("GET", "/api/plugin")[0] == 200
    status, made = http.json("POST", "/api/session", {})
    assert status == 200
    sid = made["data"]["id"]
    assert http.json("GET", f"/api/session/{sid}")[0] == 200
    fake.child(sid)
    assert len(http.json("GET", f"/api/session?parentID={sid}")[1]["data"]) == 1
    fake.shell(sid)
    assert http.json("GET", "/api/shell")[1]["data"][0]["status"] == "running"
    # A typed prompt runs; mail posted during it waits, then goes in at the step's end.
    fake.type_prompt(sid, "long answer")
    until(lambda: "session.step.started" in fake.kinds(sid))
    assert http.json("GET", "/api/session/active")[1]["data"] == {sid: {"type": "running"}}
    status, item = http.json("POST", f"/api/session/{sid}/prompt",
                             {"id": "msg_mail1", "text": "mail", "delivery": "queue"})
    assert status == 200 and item["data"]["id"] == "msg_mail1"
    assert [i["id"] for i in http.json("GET", f"/api/session/{sid}/inbox")[1]["data"]] == [
        "msg_mail1"]
    fake.release()
    until(lambda: fake.kinds(sid).count("session.step.started") == 2)
    fake.interrupt(sid)
    until(lambda: "session.execution.interrupted" in fake.kinds(sid))
    # A failed execution, a synthetic item, a delete, a fork.
    fake.auto = True
    fake.fail_next(sid)
    http.json("POST", f"/api/session/{sid}/prompt",
              {"id": "msg_mail2", "text": "again", "delivery": "queue"})
    until(lambda: "session.execution.failed" in fake.kinds(sid))
    assert http.json("POST", f"/api/session/{sid}/synthetic",
                     {"text": "note", "delivery": "steer", "resume": False})[0] == 200
    assert http.request("DELETE", f"/api/session/{sid}/inbox/msg_mail2")[0] == 204
    status, messages = http.json("GET", f"/api/session/{sid}/message?order=desc&limit=2")
    assert status == 200 and len(messages["data"]) == 2 and messages["cursor"]["next"]
    assert messages["data"][0]["type"] == "idle"
    assert http.json("POST", f"/api/session/{sid}/fork", {})[0] == 200
    # The asks: open, listed, answered.
    request, form = fake.ask(sid), fake.form(sid)
    assert [r["id"] for r in http.json("GET", f"/api/session/{sid}/permission")[1][
        "data"]] == [request]
    assert [f["id"] for f in http.json("GET", f"/api/session/{sid}/form")[1]["data"]] == [
        form]
    assert http.request("POST", f"/api/session/{sid}/permission/{request}/reply",
                        {"decision": "reject", "message": "nobody"})[0] == 204
    assert http.request("POST", f"/api/session/{sid}/permission/{request}/reply",
                        {"decision": "reject", "message": "nobody"})[0] == 404
    assert http.request("DELETE", f"/api/session/{sid}/form/{form}?message=nobody")[0] == 204
    assert http.json("GET", f"/api/session/{sid}/permission")[1]["data"] == []
    assert fake.settled == [("permissions", request, {"decision": "reject",
                                                      "message": "nobody"}),
                            ("forms", form, {"message": "nobody"})]
    kinds = set(fake.kinds())
    assert {"form.created", "permission.asked"} <= kinds
    assert {"session.created", "session.forked", "session.inbox.enqueued",
            "session.inbox.delivered", "session.inbox.cancelled",
            "session.execution.started", "session.execution.interrupted",
            "session.execution.failed", "session.step.started",
            "session.step.ended"} <= kinds
    assert fake.off_description() == []


def test_a_departure_from_the_description_is_found(fake):
    http = Http(fake.url, fake.password)
    http.json("POST", "/api/session/ses_none/prompt", {"id": "msg_1", "text": "x",
                                                       "delivery": "later"})
    sid = fake.make_session()["id"]
    http.json("POST", f"/api/session/{sid}/prompt", {"id": "nope", "text": "x",
                                                     "delivery": "later"})
    found = fake.off_description()
    assert any("delivery: 'later' not one of" in line for line in found)
    assert any("id: 'nope' does not match ^msg_" in line for line in found)
