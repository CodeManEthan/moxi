"""The trigger ledger: what cloud's after-tool row writes from `RemoteTrigger` results,
and the row as turns loads and asks it."""

from __future__ import annotations

import ast
import json
import os
import time
from pathlib import Path

import pytest

from moxi_cloud import gate, ledger, listeners, triggers

LINE = "round acme/gate   stage B2   flow full"
WAIT_S = 10.0


def body(brief, urls, *, name="a task", env="env_0123"):
    return {"name": name, "run_once_at": "2026-12-08T22:00:00Z", "job_config": {
        "ccr": {"environment_id": env,
                "events": [{"data": {"message": {"content": brief, "role": "user"}}}],
                "session_context": {"sources": [{"git_repository": {"url": url}}
                                                for url in urls]}}}}


def trigger_of(n, brief, urls, **more):
    found = {"id": f"trig_{n:04d}", "created_at": f"2026-12-08T2{n % 10}:00:00Z",
             "created_via": "api", "enabled": True,
             "mcp_connections": [{"id": "mcp_1", "name": "a connector"}],
             **body(brief, urls, name=f"task {n}")}
    found.update(more)
    return found


def result(answer, status=200):
    return {"status": status, "json": json.dumps(answer), "summary": "ok"}


class Event:
    """turns' after-tool event, as cloud's row reads it."""

    def __init__(self, tool="RemoteTrigger", tool_input=None, tool_response=None, *,
                 dropped=None, is_error=False):
        self.event, self.harness, self.session_id = "after-tool", "claude", "sess-1"
        self.env = dict(os.environ)
        self.tool, self.tool_input, self.tool_response = tool, tool_input, tool_response
        self.tool_io_dropped, self.is_error = dropped, is_error


def lines():
    path = ledger.path()
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


def big_list(n=30):
    """A list result past 100 KB: `n` triggers, each with a 4 KB brief."""
    briefs = [f"{LINE}\n" + f"brief {i} " * 500 for i in range(n)]
    found = [trigger_of(i, briefs[i], ["https://github.com/acme/api",
                                       "https://github.com/acme/loadout"],
                        created_at=f"2026-12-08T22:{59 - i:02d}:00Z")
             for i in range(n)]
    return briefs, found, result({"data": found, "has_more": False})


# -- the registration ----------------------------------------------------------------

def test_the_row_names_remote_trigger_and_its_module_is_standard_library_only():
    assert listeners.LISTENERS == (
        (("after-tool",), "moxi_cloud.ledger:on_tool", {"tools": ["RemoteTrigger"]}),
        (("ready", "turn"), "moxi_cloud.listener:ready"),
    )
    tree = ast.parse(Path(listeners.__file__).read_text(encoding="utf-8"))
    assert not [node for node in ast.walk(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom))]


def test_turns_loads_the_row_and_hands_it_a_list_result_whole(tmp_path):
    turns_listeners = pytest.importorskip("moxi_turns.listeners")
    turns = pytest.importorskip("moxi_turns")

    class Entry:
        name = "cloud"

        @staticmethod
        def load():
            return listeners

    reg = turns_listeners.load([Entry()], order=(), limit=0)
    assert reg.broken == () and reg.notices == ()
    rows = turns_listeners.after_rows(reg)
    assert list(rows) == ["moxi_cloud.ledger:on_tool"]
    assert rows["moxi_cloud.ledger:on_tool"].tools == frozenset({"RemoteTrigger"})
    _, found, response = big_list()
    assert len(response["json"]) > 100_000
    after = turns_listeners.AfterTool(rows, 2.0)
    try:
        after.ask(turns.SessionEvent(event="after-tool", harness="claude",
                                     session_id="sess-1", env=dict(os.environ),
                                     tool="RemoteTrigger", tool_use_id="tu-1",
                                     tool_input={"action": "list"},
                                     tool_response=response))
        deadline = time.monotonic() + WAIT_S
        while not any(line["kind"] == "list" for line in lines()):
            assert time.monotonic() < deadline, lines()
            time.sleep(0.02)
    finally:
        after.close()
    assert sorted(line["id"] for line in lines() if line["kind"] == "trigger") \
        == sorted(one["id"] for one in found)


# -- a list ----------------------------------------------------------------------------

def test_a_list_past_100_kb_is_written_whole_with_its_hashes_and_no_brief_text():
    briefs, found, response = big_list()
    assert len(response["json"]) > 100_000
    ledger.on_tool(Event(tool_input={"action": "list"}, tool_response=response))
    written = lines()
    assert [line["kind"] for line in written] == ["trigger"] * 30 + ["list"]
    assert written[-1]["triggers"] == 30 and written[-1]["session"] == "sess-1"
    assert written[-1]["fed"] is True
    assert written[-1]["ids"] == [one["id"] for one in found]
    first = written[0]
    assert first == {
        "at": first["at"], "kind": "trigger", "session": "sess-1", "action": "list",
        "id": "trig_0000", "name": "task 0", "created_at": "2026-12-08T22:59:00Z",
        "created_via": "api", "environment": "env_0123",
        "repos": ["acme/api", "acme/loadout"], "declared": [LINE],
        "brief_hash": triggers.brief_hash(briefs[0])}
    assert "brief 0 brief 0" not in ledger.path().read_text()


def test_the_ledger_hash_is_the_guards_hash_of_the_same_brief():
    brief = f"{LINE}\r\nBuild the thing.\r\n"
    made = body(brief, ["https://github.com/acme/api"])
    guard = triggers.judge_call("create", made, triggers.Facts(round_on=True))
    ledger.record("create", result({"id": "trig_1", **made}))
    [line] = lines()
    assert guard.brief_hash is not None and line["brief_hash"] == guard.brief_hash


def test_only_a_change_writes_a_trigger_line_and_every_list_writes_its_own():
    _, found, response = big_list(3)
    ledger.record("list", response)
    ledger.record("list", response)
    assert [line["kind"] for line in lines()] == ["trigger"] * 3 + ["list", "list"]
    found[1]["name"] = "renamed"
    ledger.record("list", result({"data": found}))
    assert [(line["kind"], line.get("name")) for line in lines()[5:]] == [
        ("trigger", "renamed"), ("list", None)]
    assert ledger.read().triggers["trig_0001"]["name"] == "renamed"


def test_a_list_with_no_triggers_still_says_the_whole_list_fed_the_ledger():
    ledger.record("list", result({"data": []}))
    [line] = lines()
    assert line["kind"] == "list" and line["triggers"] == 0
    assert line["fed"] is True and line["ids"] == []
    assert ledger.read().last_list == line["at"]


def test_a_list_line_from_before_pages_folds_as_a_feeding_whole_list():
    legacy = {"at": "2026-12-08T22:00:00Z", "kind": "list", "triggers": 3}
    target = ledger.path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(legacy) + "\n", encoding="utf-8")

    found = ledger.read()

    assert found.last_list == legacy["at"]
    assert found.page_ids == frozenset()
    assert found.not_fed_lists == ()


def test_a_first_list_page_does_not_feed_but_keeps_its_newest_first_ids():
    one = trigger_of(1, "Fix the bug.", ["https://github.com/acme/api"])
    ledger.record("list", result({"data": [one], "has_more": True}))
    trigger_line, list_line = lines()
    assert trigger_line["kind"] == "trigger" and trigger_line["id"] == "trig_0001"
    assert list_line["kind"] == "list" and list_line["fed"] is False
    assert list_line["ids"] == ["trig_0001"]
    found = ledger.read()
    assert found.last_list is None and found.page_ids == frozenset({"trig_0001"})
    assert found.not_fed_lists == (list_line["at"],)


def test_a_newest_first_page_feeds_when_its_oldest_id_was_on_an_earlier_page():
    first = [trigger_of(3, "c", [], created_at="2026-12-08T23:03:00Z"),
             trigger_of(2, "b", [], created_at="2026-12-08T23:02:00Z")]
    second = [trigger_of(4, "d", [], created_at="2026-12-08T23:04:00Z"), first[0]]
    ledger.record("list", result({"data": first, "has_more": True}))
    ledger.record("list", result({"data": second, "has_more": True}))
    list_lines = [line for line in lines() if line["kind"] == "list"]
    assert [(line["fed"], line["ids"]) for line in list_lines] == [
        (False, ["trig_0003", "trig_0002"]),
        (True, ["trig_0004", "trig_0003"]),
    ]
    found = ledger.read()
    assert found.last_list == list_lines[1]["at"]
    assert found.not_fed_lists == (list_lines[0]["at"],)


def test_a_trigger_known_only_from_get_does_not_make_a_list_page_feed():
    old = trigger_of(1, "a", [], created_at="2026-12-08T23:01:00Z")
    new = trigger_of(2, "b", [], created_at="2026-12-08T23:02:00Z")
    ledger.record("get", result(old))
    ledger.record("list", result({"data": [new, old], "has_more": True}))
    list_line = lines()[-1]
    assert list_line["kind"] == "list" and list_line["fed"] is False
    assert list_line["ids"] == ["trig_0002", "trig_0001"]
    assert ledger.read().last_list is None


@pytest.mark.parametrize("page", [
    [trigger_of(1, "a", [], created_at="2026-12-08T23:01:00Z"),
     trigger_of(2, "b", [], created_at="2026-12-08T23:02:00Z")],
    [trigger_of(1, "a", [], created_at=None)],
])
def test_a_page_not_proven_newest_first_keeps_no_ids_and_does_not_feed(page):
    ledger.record("list", result({"data": page, "has_more": True}))
    list_line = lines()[-1]
    assert list_line["kind"] == "list" and list_line["fed"] is False
    assert list_line["ids"] == [] and ledger.read().page_ids == frozenset()


# -- create, get and update ------------------------------------------------------------

def test_a_create_writes_its_trigger_and_no_list_line():
    made = trigger_of(7, "Not a build: a weekly report", ["https://github.com/acme/notes"],
                      created_via="web")
    ledger.on_tool(Event(tool_input={"action": "create", "body": {}},
                         tool_response=result(made)))
    [line] = lines()
    assert line["action"] == "create" and line["id"] == "trig_0007"
    assert line["declared"] == ["Not a build: a weekly report"]
    assert line["created_via"] == "web" and line["repos"] == ["acme/notes"]
    assert ledger.read().last_list is None


def test_a_get_wrapped_in_an_object_and_an_answer_given_parsed_both_read():
    one = trigger_of(1, "x", ["https://github.com/acme/api"])
    ledger.record("get", {"status": 200, "json": {"trigger": one}})
    two = trigger_of(2, "y", [])
    ledger.record("update", json.dumps(two))
    three = trigger_of(3, "z", [])
    ledger.record("get", [{"type": "text", "text": json.dumps(three)}])
    assert [line["id"] for line in lines()] == ["trig_0001", "trig_0002", "trig_0003"]


def test_a_trigger_with_no_readable_brief_keeps_no_hash():
    odd = {"id": "trig_9", "name": "odd", "job_config": {"ccr": {"events": "nope"}}}
    ledger.record("get", result(odd))
    [line] = lines()
    assert line["brief_hash"] is None and line["declared"] == [] and line["repos"] == []


def test_other_actions_and_other_tools_write_nothing():
    ledger.on_tool(Event(tool_input={"action": "run"}, tool_response=result({})))
    ledger.on_tool(Event(tool_input={"action": "list_runs"}, tool_response=result({})))
    ledger.on_tool(Event(tool="Bash", tool_input={"command": "ls"}, tool_response="x"))
    assert lines() == []


# -- what doesn't read -----------------------------------------------------------------

def test_a_dropped_pair_writes_one_line_saying_so_and_nothing_else():
    ledger.on_tool(Event(dropped=True))
    [line] = lines()
    assert line["kind"] == "unread" and line["dropped"] is True
    assert "4 MiB" in line["why"] and line["action"] is None
    found = ledger.read()
    assert found.dropped == 1 and found.last_dropped == line["at"]
    assert found.triggers == {} and found.last_list is None


@pytest.mark.parametrize(("response", "why"), [
    ({"status": 500, "json": "{}"}, "status 500"),
    ({"status": 200, "json": "not json"}, "not JSON"),
    (None, "no answer"),
])
def test_a_result_that_doesnt_read_writes_one_line_saying_why(response, why):
    ledger.on_tool(Event(tool_input={"action": "list"}, tool_response=response))
    [line] = lines()
    assert line["kind"] == "unread" and line["action"] == "list" and why in line["why"]
    assert line["dropped"] is False and ledger.read().last_list is None


def test_a_failed_call_and_a_call_with_no_input_each_say_so():
    ledger.on_tool(Event(tool_input={"action": "create"}, tool_response="refused",
                         is_error=True))
    ledger.on_tool(Event())
    first, second = lines()
    assert first["why"] == "the call failed" and first["action"] == "create"
    assert "didn't reach the row" in second["why"]


def test_a_fault_is_logged_and_the_row_answers_nothing(monkeypatch, caplog):
    def broken(*_args, **_kw):
        raise RuntimeError("no disk")

    monkeypatch.setattr(ledger, "record", broken)
    assert ledger.on_tool(Event(tool_input={"action": "list"},
                                tool_response=result({}))) is None
    assert "no disk" in caplog.text


def test_the_ledger_lives_in_the_gates_records_dir():
    assert ledger.path() == gate.state_dir() / "ledger.jsonl"
