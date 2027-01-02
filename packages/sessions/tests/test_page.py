"""sessions' page server in process, through loopback's strict app.

Loopback is reached as the page reaches it, through `moxi.modules.load`: sessions'
distribution doesn't require it, so these tests don't import it either. The app runs
behind `guard` with an upstream profile, as the runner serves it, with strict projection,
so a handler that sends a key its route doesn't declare, or a value of another type, fails
here as a 500.

The routes are served from a page that holds them without the asset directory, so these
tests read the routes alone; the built assets are checked on their own, against `PAGE`.

Each harness's records are written by `moxi_sessions.testing`'s builders under roots the
test's environment names, as the page server finds them in the shell's environment.
"""

from __future__ import annotations

import asyncio
import builtins
import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import archives as core_archives, modules
from moxi_sessions import archived, archivewalk, catalog, cli, page, pagehandlers, typedfind
from moxi_sessions.testing import (ClaudeTranscript, CodexRollout, OpenCodeDb, helper_run,
                                   research_pair)
from moxi_sessions.testing.claude import usage

from conftest import write_config

TOKEN = "T" * 43
SERVER_ID = "0123456789abcdef0123456789abcdef"
PORT = 4321
SESSION = "0190b000-0000-7000-8000-00000000c1a0"
THREAD = "0190c000-0000-7000-8000-0000000c0de1"
CHILD_THREAD = "0190c000-0000-7000-8000-0000000c0de9"

posix_only = pytest.mark.skipif(sys.platform == "win32",
                                reason="a directory's mode bits are POSIX's")


def loopback():
    found = modules.load("ui", interface=3)
    assert found.ok, found.reason
    return found.api.loopback


LB = loopback()

#: The page's routes, without its asset directory.
ROUTES = LB.Page(page.PAGE.routes, budget=page.BUDGET, idle_s=page.PAGE.idle_s,
                 package="moxi_sessions")


def served():
    inner = LB.app(ROUTES, module="sessions", server_id=SERVER_ID, strict=True)
    profile = LB.upstream(LB.build_table(ROUTES)[0], token=TOKEN, port=PORT)
    return LB.guard(inner, lambda: profile)


async def _send(app, path: str, query: str) -> tuple[int, dict | None]:
    headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())]
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": "GET",
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": query.encode(), "headers": headers, "state": {},
    }
    sent = {"status": 0, "body": b""}
    asked = [False]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return sent["status"], json.loads(sent["body"]) if sent["body"] else None


def get(path: str, query: str = "") -> tuple[int, dict | None]:
    return asyncio.run(_send(served(), path, query))


def read(path: str, query: str = "") -> dict:
    status, body = get(path, query)
    assert status == 200, body
    return body


def refused(path: str, query: str) -> str:
    status, body = get(path, query)
    assert status == 422, body
    return body["refused"]


def window(harness: str, session: str, extra: str = "") -> dict:
    return read("/api/window", f"harness={harness}&session={session}{extra}")


def listing(harness: str, session: str) -> dict:
    return read("/api/subagents", f"harness={harness}&session={session}")


# -- the roots, as the page server's environment names them ----------------------------------

def test_a_pi_forks_window_names_its_parent_session(tmp_path, monkeypatch):
    monkeypatch.delenv("PI_CODING_AGENT_DIR", raising=False)
    monkeypatch.setenv("PI_CODING_AGENT_SESSION_DIR", str(tmp_path / "pi"))
    research_pair(tmp_path / "pi")
    body = window("pi", "fork1", "&turns=5")
    (marker,) = [row for row in body["records"] if row.get("marker") == "fork"]
    assert marker["parent"] == "parent1"
    assert "parent_session" not in marker

@pytest.fixture
def roots(tmp_path, monkeypatch) -> dict[str, Path]:
    """Each harness's root under the test's tmp, named by the environment the page server
    reads: Claude Code's projects root, Codex's sessions root, OpenCode's data root."""
    claude_home = tmp_path / "claude-home"
    codex_home = tmp_path / "codex-home"
    data = tmp_path / "data"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(claude_home))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    return {"claude": claude_home / "projects", "codex": codex_home / "sessions",
            "opencode": data / "opencode"}


def claude_turns(root: Path, turns: int = 3) -> ClaudeTranscript:
    t = ClaudeTranscript(root)
    for n in range(turns):
        t.user(f"turn {n}")
        req = t.request(usage_block=usage(input_tokens=3, cache_read=900, output=40))
        req.thinking("which file?")
        call = req.tool_use("Read", {"file_path": "/work/project/notes.md"})
        t.tool_result(call, "the notes, which the page never sends")
        req.text(f"done {n}")
        t.turn_duration()
    return t


def codex_turns(root: Path, turns: int = 3) -> CodexRollout:
    r = CodexRollout(root)
    for n in range(turns):
        r.turn()
        r.user(f"turn {n}")
        call = r.tool_call("exec", "cat notes.md")
        r.tool_output(call, "the notes, which the page never sends")
        r.request()
        r.assistant(f"done {n}")
        r.turn_end()
    return r


def opencode_turns(root: Path, turns: int = 3) -> tuple[OpenCodeDb, object]:
    db = OpenCodeDb(root)
    s = db.session(title="fix the tests")
    for n in range(turns):
        s.user(f"turn {n}")
        a = s.assistant()
        a.step_start()
        a.tool("bash", {"command": "pytest -q"}, output="the output, never sent")
        a.text(f"done {n}")
        a.step_finish(input_tokens=900, output=40, cache_read=1200)
        a.complete()
    return db, s


def _kinds(body: dict) -> list[str]:
    return [row["kind"] for row in body["records"]]


def _texts(body: dict) -> list[str]:
    return [row["text"] for row in body["records"]
            if row["kind"] == "message" and not row["reasoning"]]


# -- the table ------------------------------------------------------------------------------

def test_the_gate_matrix_passes():
    assert LB.gate_matrix(ROUTES)


def test_the_page_declares_its_reads_and_one_gateway_read():
    """Besides the upload routes, which `test_upload_runs` walks."""
    routes = {r["path"]: r for r in LB.export(ROUTES)["routes"]
              if not r["path"].startswith("/api/uploads/")}
    assert set(routes) == {"/api/archived", "/api/window", "/api/subagents", "/api/list", "/api/more",
                           "/api/session", "/api/folders", "/api/projects", "/api/names",
                           "/api/shells", "/api/phone"}
    assert all(r["kind"] == "read" for r in routes.values())
    assert [path for path, r in routes.items() if r["gateway"]] == ["/api/phone"]
    assert not any(r["stream"] or r["confirmed"] for r in routes.values())
    assert set(routes["/api/phone"]["returns"]) == {"shape"}
    assert set(routes["/api/window"]["query"]) == {"archived", "harness", "session", "agent", "turns",
                                                  "before", "at", "kind", "earlier", "later",
                                                  "with_state"}
    assert set(routes["/api/subagents"]["query"]) == {"archived", "harness", "session"}
    assert routes["/api/window"]["query"]["harness"]["values"] == [
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot", "chat"]
    assert routes["/api/window"]["query"]["before"]["type"] == "string"


def _marks(shape: dict, at: str = "") -> dict[str, str]:
    """Each marked value of an exported shape, by its dotted place (`[]` a list's item)."""
    found = {at: shape["mark"]} if shape.get("mark") else {}
    items = shape.get("items")
    if shape["type"] == "list":
        found.update(_marks(items, at + "[]"))
    elif shape["type"] == "table":
        for key, sub in items.items():
            found.update(_marks(sub, f"{at}.{key}"))
    return found


def test_every_path_is_marked_path_and_all_content_redact():
    """One session's two routes; the list's four are walked leaf by leaf in
    `test_page_list`."""
    marks: dict[str, str] = {}
    for route in LB.export(ROUTES)["routes"]:
        if route["path"] not in ("/api/window", "/api/subagents"):
            continue
        for key, shape in route["returns"].items():
            marks.update({f"{route['path']} {k}": v for k, v in _marks(shape, key).items()})
    assert {k for k, v in marks.items() if v == "path"} == {
        "/api/window archive_root", "/api/subagents archive_root", "/api/window path", "/api/window header.cwd", "/api/subagents entries[].path",
        "/api/subagents unreadable_parts[].where"}
    assert {k for k, v in marks.items() if v == "redact"} == {
        "/api/window header.title", "/api/window records[].text",
        "/api/window records[].summary", "/api/window records[].title",
        "/api/subagents reason", "/api/subagents entries[].description",
        "/api/subagents unreadable_parts[].reason"}


def test_no_shape_has_room_for_a_tool_input_or_output_or_a_raw_record():
    record = page.RECORD.items
    for key in ("input", "output", "extra", "raw", "fields", "content_kinds"):
        assert key not in record
    assert "unknown" in record and "truncated" in record


def test_the_announcement_offers_the_page_and_imports_none_of_it():
    from moxi_sessions import module

    assert module.PAGE == "moxi_sessions.page:PAGE"
    assert "ui" in module.OPTIONAL
    assert module.INTERFACES == frozenset({2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,
                                           21, 22, 23})
    probe = ("import sys, moxi_sessions.module, moxi_sessions.cli, moxi_sessions.api\n"
             "print(sorted(m for m in sys.modules if m.startswith(('moxi_ui', "
             "'moxi_sessions.page'))))")
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True,
                          timeout=60, check=True)
    assert done.stdout.strip() == "[]"


def test_the_announcement_declares_the_page_the_window_block_and_both_facts():
    from moxi_sessions import module

    assert set(module.COMPONENTS) == {"page", "window", "project-facts", "session-facts"}
    for name, decl in module.COMPONENTS.items():
        assert decl["script"] == f"{name}.js"
        assert decl["contract"] == 1
        assert (decl["place"] == "page") == (name == "page")
    block = module.COMPONENTS["window"]
    assert block["place"] == "block" and not block.get("home", False)
    attrs = block["attributes"]
    assert set(attrs) == {"harness", "session", "agent", "at", "kind", "archived"}
    assert attrs["archived"]["type"] == "bool" and not attrs["archived"].get("required", False)
    assert attrs["at"]["type"] == "string" and not attrs["at"].get("required", False)
    assert attrs["kind"]["values"] == ["user", "assistant", "tool", "result"]
    assert attrs["harness"] == {"type": "enum",
                                "values": ["claude", "codex", "opencode", "muse", "grok",
                                           "antigravity", "pi", "copilot", "chat"],
                                "required": True, "doc": attrs["harness"]["doc"]}
    assert attrs["session"]["type"] == "string" and attrs["session"]["required"] is True
    assert attrs["agent"]["type"] == "string" and not attrs["agent"].get("required", False)
    assert "attributes" not in module.COMPONENTS["page"]
    facts = module.COMPONENTS["project-facts"]
    assert facts["place"] == "inline" and not facts.get("home", False)
    assert {name: attr["type"] for name, attr in facts["attributes"].items()} == {
        "projects": "string", "open": "string"}
    assert not any(attr.get("required") for attr in facts["attributes"].values())
    home = module.COMPONENTS["session-facts"]
    assert (home["place"], home["home"], home["home_as"], home["about"], home["order"]) == (
        "block", True, "facts", "session", 30)
    assert "attributes" not in home


def test_the_shells_component_check_places_every_component_sessions_declares():
    from moxi_sessions import module

    snapshot = pytest.importorskip("moxi_ui.snapshot", reason="ui is not installed")
    placed, refused = snapshot.check_components(
        "sessions", module.COMPONENTS, has_page=True, assets=LB.export(page.PAGE)["assets"])
    assert refused == []
    seat = {item["name"]: item for item in placed}["session-facts"]
    assert (seat["home_as"], seat["about"]) == ("facts", ["session"])


def test_the_export_carries_the_measured_budget():
    assert LB.export(ROUTES)["budget"] == {"rss": "104M", "fds": 32} == page.BUDGET
    assert page.PAGE.budget == ROUTES.budget


def test_each_component_is_a_built_asset_of_the_page():
    from moxi_sessions import module

    exported = LB.export(page.PAGE)
    assert {"page.js", "window.js", "project-facts.js", "session-facts.js"} <= set(exported["assets"])
    for decl in module.COMPONENTS.values():
        assert decl["script"] in exported["assets"]
    assert {r["path"] for r in exported["routes"]} == {
        "/api/archived", "/api/window", "/api/subagents", "/api/list", "/api/more", "/api/session",
        "/api/folders", "/api/projects", "/api/names", "/api/shells", "/api/phone",
        "/api/uploads/file", "/api/uploads/formats", "/api/uploads/open",
        "/api/uploads/runs", "/api/uploads/start"}
    assert LB.gate_matrix(page.PAGE)


# -- the window, for each harness -----------------------------------------------------------

def test_a_claude_window_sends_each_record_as_its_view_row(roots):
    t = claude_turns(roots["claude"], 1)
    t.title("fix the tests")
    t.write()
    body = window("claude", SESSION)
    assert body["shape"] == 1 and body["harness"] == "claude"
    assert body["harness_names"] == {
        "claude": "Claude Code", "codex": "Codex", "opencode": "OpenCode",
        "muse": "Muse Code", "grok": "Grok Build", "antigravity": "Antigravity", "pi": "Pi",
        "copilot": "Copilot CLI", "chat": "Chat"}
    assert body["session"] == SESSION and body["agent"] is None
    assert body["path"] == str(t.path)
    assert body["header"]["cwd"] == "/work/project"
    assert body["header"]["version"] == "2.1.314"
    assert body["header"]["title"] == "fix the tests"
    assert body["turns"] == 5 and body["has_earlier"] is False and body["before"] is None
    rows = body["records"]
    assert _texts(body) == ["turn 0", "done 0"]
    thought = next(r for r in rows if r["kind"] == "message" and r["reasoning"])
    assert thought["text"] == "which file?" and thought["role"] == "assistant"
    call = next(r for r in rows if r["kind"] == "tool_call")
    assert call["name"] == "Read" and "notes.md" in call["summary"]
    result = next(r for r in rows if r["kind"] == "tool_result")
    assert result["call_id"] == call["call_id"]
    assert result["size_bytes"] == len(b"the notes, which the page never sends")
    request = next(r for r in rows if r["kind"] == "request")
    assert request["model"] == "claude-model-x" and request["output_tokens"] == 40
    assert request["input_tokens"] == 903
    assert any(r["kind"] == "marker" and r["marker"] == "turn_end"
               and r["duration_ms"] == 1200 for r in rows)
    assert body["last_activity"] == max(r["time"] for r in rows if "time" in r)
    assert all({"kind", "raw_kind", "at", "unknown"} <= set(r) for r in rows)
    assert all(set(r["at"]) == {"line", "offset"} for r in rows)
    assert "never sends" not in json.dumps(body)


def test_a_field_the_harness_did_not_say_is_left_out_and_named(roots):
    claude_turns(roots["claude"], 1).write()
    request = next(r for r in window("claude", SESSION)["records"] if r["kind"] == "request")
    # Claude Code writes no cost of its own.
    assert "cost_usd" in request["unknown"] and "cost_usd" not in request


def test_a_value_of_a_type_the_row_does_not_carry_is_named_unknown(roots):
    t = ClaudeTranscript(roots["claude"])
    t.user("hi")
    t.assistant("there", model=5, requested_model=None)
    t.write()
    rows = window("claude", SESSION)["records"]
    request = next(r for r in rows if r["kind"] == "request")
    assert "model" not in request and "model" in request["unknown"]


def test_each_window_row_says_who_wrote_it_and_null_for_neither_message_nor_call(roots):
    t = ClaudeTranscript(roots["claude"])
    t.user("Do the thing.", origin="human")
    req = t.request()
    call = req.tool_use("Read", {"file_path": "/work/project/notes.md"})
    t.tool_result(call, "the notes")
    req.text("Done.")
    t.user("== comms: 1 message ==", origin="plugin", new_prompt=False, isMeta=True)
    t.user("<task-notification>\n<task-id>a1</task-id>\n</task-notification>",
           origin="task-notification", new_prompt=False)
    t.user("no mark on this one", new_prompt=False)
    t.turn_duration()
    t.write()
    rows = window("claude", SESSION)["records"]
    said = [(r["kind"], r.get("text"), r["writer"]) for r in rows
            if r["kind"] in ("message", "tool_call")]
    assert said == [
        ("message", "Do the thing.", "person"),
        ("tool_call", None, "model"),
        ("message", "Done.", "model"),
        ("message", "== comms: 1 message ==", "hook"),
        ("message", "<task-notification>\n<task-id>a1</task-id>\n</task-notification>",
         "task"),
        ("message", "no mark on this one", "unknown"),
    ]
    assert all(r["writer"] is None for r in rows
               if r["kind"] not in ("message", "tool_call"))
    assert {r["kind"] for r in rows} >= {"tool_result", "request", "marker"}


def test_a_window_sends_hook_records_with_their_event_label_outcome_and_text(roots):
    t = ClaudeTranscript(roots["claude"])
    t.hook_added("the roster", event="SessionStart")
    t.user("Do the thing.", origin="human")
    t.hook_added("x" * (page.TEXT_MAX + 10))
    req = t.request()
    call = req.tool_use("Bash", {"command": "rm -rf build"})
    t.tool_result(call, "PreToolUse:Bash hook error: Refused before it ran.",
                  is_error=True)
    t.hook_blocked("answer your mail first")
    t.turn_duration()
    t.write()
    rows = window("claude", SESSION)["records"]
    hooks = [r for r in rows if r["kind"] == "hook"]
    assert [(h["event"], h["label"], h["outcome"], h["writer"]) for h in hooks] == [
        ("SessionStart", "SessionStart", "added", None),
        ("UserPromptSubmit", "UserPromptSubmit", "added", None),
        ("PreToolUse", "PreToolUse:Bash", "refused", None),
        ("Stop", "Stop", "refused", None)]
    assert hooks[0]["text"] == "the roster" and hooks[0]["truncated"] is False
    assert hooks[1]["text_bytes"] == page.TEXT_MAX + 10 and hooks[1]["truncated"] is True
    assert len(hooks[1]["text"].encode()) == page.TEXT_MAX
    assert hooks[2]["text"] == "Refused before it ran."
    assert any(r["kind"] == "tool_result" and r["is_error"] for r in rows)
    assert hooks[3]["text"] == "answer your mail first"


def test_a_codex_window_sends_its_turns_requests_and_limits(roots):
    r = codex_turns(roots["codex"], 1)
    r.write()
    body = window("codex", THREAD)
    assert body["path"] == str(r.path) and body["header"]["cwd"] == "/work/project"
    assert body["header"]["version"] == "0.153.0"
    assert _texts(body)[-2:] == ["turn 0", "done 0"]
    kinds = _kinds(body)
    assert {"message", "tool_call", "tool_result", "request", "limits", "marker"} <= set(kinds)
    limits = next(row for row in body["records"] if row["kind"] == "limits")
    assert limits["limit_id"] == "codex"
    assert [w["name"] for w in limits["windows"]] == ["primary", "secondary"]
    assert limits["windows"][0]["used_percent"] == 5.0
    assert "never sends" not in json.dumps(body)


def test_an_opencode_window_reads_the_session_row(roots):
    db, s = opencode_turns(roots["opencode"], 1)
    db.write()
    body = window("opencode", s.id)
    assert body["header"]["title"] == "fix the tests"
    assert body["header"]["cwd"] == "/work/project"
    assert body["path"] == str(db.path) and body["ended"] == "start"
    assert _texts(body) == ["turn 0", "done 0"]
    assert all("table" in r["at"] and "id" in r["at"] for r in body["records"])
    request = next(row for row in body["records"] if row["kind"] == "request")
    assert request["output_tokens"] == 40
    assert "never sent" not in json.dumps(body)


# -- paging back ----------------------------------------------------------------------------

@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_before_pages_back_through_every_turn_once(harness, roots):
    if harness == "claude":
        claude_turns(roots["claude"], 3).write()
        session = SESSION
    elif harness == "codex":
        codex_turns(roots["codex"], 3).write()
        session = THREAD
    else:
        db, s = opencode_turns(roots["opencode"], 3)
        db.write()
        session = s.id
    first = window(harness, session, "&turns=2")
    assert first["turns"] == 2 and first["has_earlier"] is True
    assert isinstance(first["before"], str)
    second = window(harness, session, f"&turns=2&before={first['before']}")
    assert second["has_earlier"] is False and second["before"] is None
    whole = window(harness, session, "&turns=50")
    assert second["records"] + first["records"] == whole["records"]
    assert [t for t in _texts(second) + _texts(first)] == [
        "turn 0", "done 0", "turn 1", "done 1", "turn 2", "done 2"]


@pytest.mark.parametrize("harness, before", [
    ("claude", "abc"), ("claude", "-1"), ("claude", "1.5"), ("codex", "msg_x"),
    ("claude", ""),
])
def test_a_before_that_is_not_a_byte_offset_is_refused(harness, before, roots):
    claude_turns(roots["claude"], 1).write()
    codex_turns(roots["codex"], 1).write()
    session = SESSION if harness == "claude" else THREAD
    said = refused("/api/window", f"harness={harness}&session={session}&before={before}")
    assert "byte offset" in said


def test_a_before_naming_no_opencode_message_is_refused(roots):
    db, s = opencode_turns(roots["opencode"], 1)
    db.write()
    said = refused("/api/window", f"harness=opencode&session={s.id}&before=msg_nothing")
    assert "names no message" in said
    assert "empty" in refused("/api/window", f"harness=opencode&session={s.id}&before=")


# -- around a moment ------------------------------------------------------------------------

def _calls(root: Path, n: int, *, step: float = 1.0) -> ClaudeTranscript:
    """One turn of `n` tool calls, each with its result, a record a second."""
    t = ClaudeTranscript(root, step=step)
    t.user("look at every file")
    req = t.request()
    for i in range(n):
        call = req.tool_use("Read", {"file_path": f"/work/project/f{i}.md"})
        t.tool_result(call, f"file {i}")
    req.text("read them all")
    return t


def _whole(harness: str, session: str) -> list[dict]:
    return _plain(window(harness, session, "&turns=50")["records"])


def _keys(rows: list[dict]) -> list[tuple]:
    return [(row["at"].get("offset"), row["at"].get("id"), row["kind"], row["raw_kind"])
            for row in rows]


def _plain(rows: list[dict]) -> list[dict]:
    """The rows without their line numbers, which a backward read doesn't know."""
    return [{**row, "at": {k: v for k, v in row["at"].items() if k != "line"}}
            for row in rows]


@pytest.mark.parametrize("harness", ["claude", "codex", "opencode"])
def test_at_reads_the_records_around_the_moment_counted_as_records(harness, roots):
    if harness == "claude":
        claude_turns(roots["claude"], 3).write()
        session = SESSION
    elif harness == "codex":
        codex_turns(roots["codex"], 3).write()
        session = THREAD
    else:
        db, s = opencode_turns(roots["opencode"], 3)
        db.write()
        session = s.id
    whole = _whole(harness, session)
    timed = [i for i, row in enumerate(whole) if isinstance(row.get("time"), (int, float))]
    mid = timed[len(timed) // 2]
    body = window(harness, session, f"&at={whole[mid]['time']}&earlier=2&later=3")
    rows, here = _keys(body["records"]), body["here"]
    keys = _keys(whole)
    assert body["records"][here]["time"] == whole[mid]["time"]
    first = keys.index(rows[0])
    # A backward read and a forward one can word a record differently (a Codex request's
    # turn), so the records are matched by where they were read.
    assert rows == keys[first:first + len(rows)] and here <= 2
    assert len(rows) - here - 1 <= 3
    assert body["has_earlier"] is (first > 0)
    assert body["has_later"] is (first + len(rows) < len(whole))
    assert not {"turns", "before", "ended"} & set(body)


def test_a_turn_longer_than_the_window_is_cut_to_the_records_asked_for(roots):
    t = _calls(roots["claude"], 100)
    t.write()
    whole = _whole("claude", SESSION)
    assert len(whole) > 200
    at = whole[101]["time"]
    body = window("claude", SESSION, f"&at={at}&earlier=5&later=5")
    assert len(body["records"]) == 11 and body["here"] == 5
    assert _plain(body["records"]) == whole[96:107]
    assert body["has_earlier"] is True and body["has_later"] is True


def test_short_turns_give_records_across_several_turns(roots):
    claude_turns(roots["claude"], 5).write()
    whole = _whole("claude", SESSION)
    at = next(row["time"] for row in whole if row.get("text") == "turn 2")
    body = window("claude", SESSION, f"&at={at}")
    # 30 on either side holds the whole session.
    assert _plain(body["records"]) == whole
    assert body["records"][body["here"]]["text"] == "turn 2"
    assert body["has_earlier"] is False and body["has_later"] is False


@pytest.mark.parametrize("kind, wanted", [
    ("user", ("message", "user")), ("assistant", ("message", "assistant")),
    ("tool", ("tool_call", None)), ("result", ("tool_result", None)),
])
def test_of_several_records_of_one_time_the_first_of_the_kind_is_here(kind, wanted, roots):
    t = ClaudeTranscript(roots["claude"], step=0.0)
    t.user("before")
    req = t.request()
    req.thinking("hmm")
    call = req.tool_use("Read", {"file_path": "/work/project/a.md"})
    t.tool_result(call, "a")
    req.text("after")
    t.write()
    body = window("claude", SESSION, f"&at={t.clock}&kind={kind}")
    row = body["records"][body["here"]]
    assert (row["kind"], row.get("role")) == wanted
    assert row.get("reasoning") is not True
    # Without a kind, the first of the equally close.
    plain = window("claude", SESSION, f"&at={t.clock}")
    assert plain["here"] == 0


def test_both_ends_of_a_session(roots):
    t = _calls(roots["claude"], 10)
    t.write()
    whole = _whole("claude", SESSION)
    start = window("claude", SESSION, f"&at={whole[0]['time'] - 1000}&earlier=4&later=4")
    assert start["here"] == 0 and _plain(start["records"]) == whole[:5]
    assert start["has_earlier"] is False and start["has_later"] is True
    timed = [row for row in whole if isinstance(row.get("time"), (int, float))]
    end = window("claude", SESSION, f"&at={timed[-1]['time'] + 1000}&earlier=4&later=4")
    assert end["records"][end["here"]]["time"] == timed[-1]["time"]
    assert _plain(end["records"]) == whole[-len(end["records"]):]
    assert end["has_later"] is False and end["has_earlier"] is True


def test_earlier_and_later_stop_at_480_each(roots):
    t = _calls(roots["claude"], 600)
    t.write()
    whole = _whole("claude", SESSION)
    mid = 600
    body = window("claude", SESSION, f"&at={whole[mid]['time']}&earlier=480&later=480")
    assert len(body["records"]) == 961 and body["here"] == 480
    assert _plain(body["records"]) == whole[mid - 480:mid + 481]
    assert body["has_earlier"] is True and body["has_later"] is True
    for side in ("earlier", "later"):
        status, _ = get("/api/window", f"harness=claude&session={SESSION}&at=1&{side}=481")
        assert status == 400


def test_here_is_the_same_record_on_every_page(roots):
    t = ClaudeTranscript(roots["claude"])
    at = t.clock + 5000.0
    t.clock = at + 10.0
    t.user("near, not nearest")
    t.clock = at + 2000.0
    req = t.request()
    for i in range(100):
        call = req.tool_use("Read", {"file_path": f"/work/project/f{i}.md"})
        t.tool_result(call, f"file {i}")
    t.clock = at
    t.user("the moment")
    t.clock = at + 3000.0
    t.user("later on")
    t.write()
    texts = []
    for earlier, later in ((0, 0), (5, 5), (60, 60), (480, 480)):
        body = window("claude", SESSION, f"&at={at}&earlier={earlier}&later={later}")
        texts.append(body["records"][body["here"]].get("text"))
        assert len(body["records"]) - body["here"] - 1 <= later
    assert texts == ["the moment"] * 4


def test_a_session_with_no_times_answers_as_without_at(roots):
    t = claude_turns(roots["claude"], 2)
    t.lines = [json.dumps({k: v for k, v in json.loads(line).items() if k != "timestamp"})
               for line in t.lines]
    t.write()
    body = window("claude", SESSION, "&at=1793354400&kind=user")
    plain = window("claude", SESSION)
    assert body == plain and "here" not in body and body["turns"] == 5


def test_without_at_the_window_answers_as_before(roots):
    claude_turns(roots["claude"], 3).write()
    body = window("claude", SESSION, "&turns=2")
    assert {"turns", "before", "ended", "has_earlier"} <= set(body)
    assert "here" not in body and "has_later" not in body


@pytest.mark.parametrize("extra, said", [
    ("&at=1793354400&turns=2", "no turns or before"),
    ("&at=1793354400&before=0", "no turns or before"),
    ("&kind=user", "go with at"),
    ("&earlier=3", "go with at"),
    ("&later=3", "go with at"),
    ("&at=1793354400&earlier=-1", "0 or more"),
    ("&at=soon", "epoch seconds"),
])
def test_at_with_turns_or_before_and_its_keys_without_at_are_refused(extra, said, roots):
    claude_turns(roots["claude"], 1).write()
    assert said in refused("/api/window", f"harness=claude&session={SESSION}{extra}")


# -- with its state -------------------------------------------------------------------------

def test_with_state_a_shown_window_is_the_same_answer_with_its_state(roots):
    claude_turns(roots["claude"], 2).write()
    plain = window("claude", SESSION)
    body = window("claude", SESSION, "&with_state=1")
    assert body.pop("state") == "shown" and body == plain
    moment = window("claude", SESSION, f"&with_state=1&at={plain['records'][0]['time']}")
    assert moment["state"] == "shown" and moment["here"] == 0


def test_with_state_a_session_nowhere_sessions_reads_is_missing(roots):
    claude_turns(roots["claude"], 1).write()
    assert "was found" in refused("/api/window", "harness=claude&session=nothing")
    body = window("claude", "nothing", "&with_state=1")
    assert body["state"] == "missing" and body["line"] == pagehandlers.MISSING_LINE
    assert body["session"] == "nothing" and body["agent"] is None
    assert "records" not in body and "header" not in body


def _unlistable(root):
    """A file where the harness's folder goes, so the folder can't be listed, for any
    user on any system."""
    root.parent.mkdir(parents=True, exist_ok=True)
    root.write_text("", encoding="utf-8")
    return (f"{root} couldn't be read, so Moxi couldn't look there: not a directory "
            "(absent or unmounted?).")


def test_with_state_a_live_root_that_cant_be_read_is_unreadable_with_why(roots):
    why = _unlistable(roots["claude"])
    said = refused("/api/window", "harness=claude&session=nothing")
    assert said.startswith("no claude session nothing was found (") and why not in said
    body = window("claude", "nothing", "&with_state=1")
    assert body["state"] == "unreadable" and body["line"] == why
    assert body["session"] == "nothing" and "records" not in body


def test_with_state_a_subagent_the_listing_lacks_is_missing(roots):
    t = claude_turns(roots["claude"], 1)
    sub = t.subagent("child1")
    sub.user("hi")
    t.write()
    assert "has no subagent" in refused("/api/window",
                                        f"harness=claude&session={SESSION}&agent=other")
    body = window("claude", SESSION, "&agent=other&with_state=1")
    assert body["state"] == "missing" and body["agent"] == "other"
    assert body["line"] == pagehandlers.MISSING_LINE


def test_with_state_a_compressed_rollout_is_unreadable_with_why(roots):
    r = codex_turns(roots["codex"], 1)
    r.path = r.path.with_name(r.path.name + ".zst")
    r.write()
    said = refused("/api/window", f"harness=codex&session={THREAD}")
    body = window("codex", THREAD, "&with_state=1")
    assert body["state"] == "unreadable" and body["line"] == said
    assert "records" not in body


def test_with_state_a_wrong_ask_is_still_refused(roots):
    claude_turns(roots["claude"], 1).write()
    assert "go with at" in refused(
        "/api/window", f"harness=claude&session={SESSION}&kind=user&with_state=1")
    status, _ = get("/api/window", f"harness=claude&session={SESSION}&with_state=yes")
    assert status == 400


def test_turns_below_one_is_refused_and_over_its_max_is_a_400(roots):
    claude_turns(roots["claude"], 1).write()
    assert "1 or more" in refused("/api/window", f"harness=claude&session={SESSION}&turns=0")
    status, _ = get("/api/window", f"harness=claude&session={SESSION}&turns=51")
    assert status == 400


@pytest.mark.parametrize("query", [
    "harness=gemini&session=x",
    f"session={SESSION}",
    "harness=claude",
    f"harness=claude&session={'a' * 257}",
    f"harness=claude&session={SESSION}&path=/etc",
])
def test_the_routes_own_checks_are_a_400(query, roots):
    assert get("/api/window", query)[0] == 400


# -- the text cap ---------------------------------------------------------------------------

def test_a_long_message_is_cut_at_the_cap_on_a_character_edge(roots):
    t = ClaudeTranscript(roots["claude"])
    long = "é" * 40000                                      # 80,000 bytes in UTF-8
    t.user(long)
    t.assistant("short")
    t.write()
    rows = window("claude", SESSION)["records"]
    user = next(r for r in rows if r["kind"] == "message" and r["role"] == "user")
    assert user["truncated"] is True and user["text_bytes"] == 80000
    assert user["text"] == "é" * (pagehandlers.TEXT_MAX // 2)
    short = next(r for r in rows if r["kind"] == "message" and r["role"] == "assistant")
    assert short["truncated"] is False and short["text_bytes"] == 5


# -- finding fails --------------------------------------------------------------------------

def test_a_session_no_root_holds_is_refused_with_each_probe(roots):
    roots["claude"].mkdir(parents=True)
    said = refused("/api/window", f"harness=claude&session={SESSION}")
    assert f"no claude session {SESSION} was found" in said and "miss" in said
    said = refused("/api/subagents", f"harness=codex&session={THREAD}")
    assert f"no codex session {THREAD}" in said


def test_an_id_the_search_does_not_look_up_is_refused(roots):
    roots["claude"].mkdir(parents=True)
    said = refused("/api/window", "harness=claude&session=..%2Fetc")
    assert "not a session id the search looks up" in said


def test_a_missing_opencode_database_is_refused_with_its_reason(roots):
    said = refused("/api/window", "harness=opencode&session=ses_nothing")
    assert "unreadable" in said


def test_a_compressed_rollout_alone_is_refused_with_why(roots):
    r = codex_turns(roots["codex"], 1)
    r.path = r.path.with_name(r.path.name + ".zst")
    r.write()
    said = refused("/api/window", f"harness=codex&session={THREAD}")
    assert "zstd" in said


def test_an_unreadable_config_is_refused(roots, own_config):
    write_config(own_config, "this is = = not toml\n")
    said = refused("/api/window", f"harness=claude&session={SESSION}")
    assert "config cannot be read" in said


# -- subagents ------------------------------------------------------------------------------

def test_a_claude_subagent_is_listed_and_opened_under_its_session(roots):
    t = claude_turns(roots["claude"], 1)
    sub = t.subagent("a0190b0000000001", description="Look into the failing test",
                     tool_use_id="toolu_9")
    sub.user("look into it")
    sub.assistant("found it")
    t.write()
    body = listing("claude", SESSION)
    assert body["shape"] == 1 and body["state"] == "listed" and body["reason"] is None
    [entry] = body["entries"]
    assert entry["agent_id"] == "a0190b0000000001"
    assert entry["session"] == SESSION and entry["agent"] == "a0190b0000000001"
    assert entry["route"] == f"claude/{SESSION}/a0190b0000000001"
    assert entry["description"] == "Look into the failing test"
    assert entry["agent_type"] == "general-purpose" and entry["tool_use_id"] == "toolu_9"
    assert entry["path"] == str(sub.path) and entry["size"] == sub.path.stat().st_size
    opened = window("claude", SESSION, "&agent=a0190b0000000001")
    assert opened["agent"] == "a0190b0000000001" and opened["path"] == str(sub.path)
    assert _texts(opened) == ["look into it", "found it"]
    assert all(r["agent_id"] == "a0190b0000000001" for r in opened["records"])


def test_a_copilot_helper_and_its_own_helper_are_listed_and_opened_under_the_session(
        tmp_path, monkeypatch):
    monkeypatch.setenv("COPILOT_HOME", str(tmp_path / "copilot"))
    session, wrote = helper_run(tmp_path / "copilot" / "session-state")
    kid, grand = wrote["agents"]["kid"], wrote["agents"]["grand"]
    body = listing("copilot", session.session_id)
    assert body["state"] == "listed" and body["unreadable_parts"] == []
    assert [(e["agent_id"], e["parent_agent_id"], e["route"]) for e in body["entries"]] == [
        (kid, None, f"copilot/{session.session_id}/{kid}"),
        (grand, kid, f"copilot/{session.session_id}/{grand}")]
    assert {e["path"] for e in body["entries"]} == {str(session.path)}
    assert _texts(window("copilot", session.session_id)) == ["Start the helpers.", "started"]
    for agent, said in ((kid, ["do kid", "kid done"]), (grand, ["do grand", "grand done"])):
        opened = window("copilot", session.session_id, f"&agent={agent}")
        assert opened["agent"] == agent and opened["path"] == str(session.path)
        assert _texts(opened) == said
        assert all(r["agent_id"] == agent for r in opened["records"])
    said = refused("/api/window", f"harness=copilot&session={session.session_id}&agent=a99")
    assert f"session {session.session_id} has no subagent a99" in said


def test_a_subagent_the_session_does_not_hold_is_refused(roots):
    claude_turns(roots["claude"], 1).write()
    said = refused("/api/window", f"harness=claude&session={SESSION}&agent=a99")
    assert f"session {SESSION} has no subagent a99" in said


@pytest.mark.parametrize("harness", ["codex", "opencode"])
def test_an_agent_is_refused_where_a_subagent_is_a_session_of_its_own(harness, roots):
    said = refused("/api/window", f"harness={harness}&session=x&agent=y")
    assert "a session of its own" in said


def test_a_session_with_no_subagents_lists_none(roots):
    claude_turns(roots["claude"], 1).write()
    body = listing("claude", SESSION)
    assert body["state"] == "none" and body["entries"] == [] and body["reason"] is None


@posix_only
def test_a_subagent_dir_that_cannot_be_listed_is_unreadable_with_why(roots):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root reads a directory whatever its mode")
    t = claude_turns(roots["claude"], 1)
    t.subagent().assistant("x")
    t.write()
    subagents_dir = t.path.with_suffix("") / "subagents"
    subagents_dir.chmod(0)
    try:
        body = listing("claude", SESSION)
    finally:
        subagents_dir.chmod(0o755)
    assert body["state"] == "unreadable" and "cannot be listed" in body["reason"]


def test_an_opencode_child_opens_as_a_session_of_its_own(roots):
    db, s = opencode_turns(roots["opencode"], 1)
    child = s.child(title="look into it")
    child.user("look")
    a = child.assistant()
    a.step(text="looked", input_tokens=5, output=3)
    a.complete()
    db.write()
    [entry] = listing("opencode", s.id)["entries"]
    assert entry["session"] == child.id and entry["agent"] is None
    assert entry["route"] == f"opencode/{child.id}"
    opened = window("opencode", child.id)
    assert opened["header"]["parent"] == s.id
    assert _texts(opened) == ["look", "looked"]


def test_a_codex_subagent_thread_opens_as_a_session_of_its_own(roots):
    r = codex_turns(roots["codex"], 1)
    child = r.spawn(CHILD_THREAD, "explore")
    child.turn()
    child.user("explore")
    child.assistant("explored")
    r.write()
    child.write()
    body = listing("codex", THREAD)
    assert body["state"] == "listed"
    [entry] = body["entries"]
    assert entry["session"] == CHILD_THREAD and entry["agent"] is None
    assert entry["route"] == f"codex/{CHILD_THREAD}"
    assert entry["description"] == "/root/explore"
    opened = window("codex", CHILD_THREAD)
    assert opened["header"]["parent"] == THREAD
    assert _texts(opened)[-2:] == ["explore", "explored"]


def notification(call_id: str | None, status: str = "completed", *, interim: bool = False,
                 task_id: str = "a1") -> str:
    """A task notification as Claude Code writes one into the parent; with no call id,
    as it writes a later one, which names the task (the agent's id) only."""
    note = ("This agent stopped with background work of its own still running. It may "
            "resume on its own when that work completes or reports, and the same task-id "
            "notifies again if it does; the result below may be interim."
            if interim else "A task-notification fires each time this agent stops.")
    call = "" if call_id is None else f"<tool-use-id>{call_id}</tool-use-id>\n"
    return (f"<task-notification>\n<task-id>{task_id}</task-id>\n{call}"
            f"<status>{status}</status>\n<summary>Agent finished"
            f"</summary>\n<note>{note}</note>\n<result>done</result>\n"
            "</task-notification>")


def spawned(t: ClaudeTranscript, agent: str, *, background: bool,
            parent: ClaudeTranscript | None = None, finished: bool = False) -> str:
    """An `Agent` call in `parent` (else `t`), its subagent's file beside `t` saying
    something, and the call's result: a background launch's acknowledgement, or a
    foreground subagent's answer. With `finished` the sidecar says `finished: true`.
    Returns the call id."""
    spawner = parent or t
    call = spawner.request().tool_use("Agent", {"prompt": "look", "description": "look"})
    sub = t.subagent(agent, tool_use_id=call,
                     parent_agent_id=None if parent is None else "a0190b00000000a1")
    if finished:
        sub.sidecar["finished"] = True
    sub.user("look")
    sub.assistant("found it")
    if background:
        spawner.tool_result(call, "Async agent launched successfully.\nagentId: x",
                            toolUseResult={"isAsync": True, "status": "async_launched",
                                           "agentId": agent})
    else:
        spawner.tool_result(call, [{"type": "text", "text": "found it"}],
                            toolUseResult={"status": "completed", "agentId": agent})
    return call


def by_agent(body: dict) -> dict[str, dict]:
    return {entry["agent_id"]: entry for entry in body["entries"]}


def test_each_claude_subagent_carries_its_start_last_record_and_where_it_ended(roots):
    t = claude_turns(roots["claude"], 1)
    spawned(t, "a0190b0000000001", background=False)
    done = spawned(t, "a0190b0000000002", background=True)
    interim = spawned(t, "a0190b0000000003", background=True)
    spawned(t, "a0190b0000000004", background=True)            # still running
    t.user(notification(done), origin="task-notification")
    t.user(notification(interim), origin="task-notification")
    t.user(notification(interim, interim=True), origin="task-notification")
    t.write()

    entries = by_agent(listing("claude", SESSION))

    fore = entries["a0190b0000000001"]
    assert fore["started"] is not None and fore["last_at"] >= fore["started"]
    assert fore["ended"]["status"] == "completed" and fore["ended"]["at"] is not None
    assert entries["a0190b0000000002"]["ended"]["status"] == "completed"
    assert entries["a0190b0000000003"]["ended"] is None      # its newest is interim
    assert entries["a0190b0000000004"]["ended"] is None      # only the launch's reply
    for entry in entries.values():
        assert entry["started"] is not None and entry["last_at"] is not None


def test_a_later_notification_ends_a_subagent_whose_last_one_was_interim(roots):
    t = claude_turns(roots["claude"], 1)
    call = spawned(t, "a0190b0000000002", background=True)
    t.user(notification(call, interim=True), origin="task-notification")
    t.write()
    assert listing("claude", SESSION)["entries"][0]["ended"] is None

    t.user(notification(call, "failed"), origin="task-notification")
    t.flush()
    assert listing("claude", SESSION)["entries"][0]["ended"]["status"] == "failed"


# Each notification as (names the call, interim, status); the newest decides.
_BY_TASK_ID = {
    "interim by call, then ended by task id":
        ([(True, True, "completed"), (False, False, "completed")], "completed"),
    "interim by call, interim by task id, then ended by task id":
        ([(True, True, "completed"), (False, True, "completed"),
          (False, False, "failed")], "failed"),
    "only ever by task id":
        ([(False, True, "completed"), (False, False, "completed")], "completed"),
    "ended by call, then interim by task id":
        ([(True, False, "completed"), (False, True, "completed")], None),
}


@pytest.mark.parametrize("told,status", list(_BY_TASK_ID.values()), ids=list(_BY_TASK_ID))
def test_a_notification_naming_the_task_alone_counts_as_the_subagents(told, status, roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    for names_call, interim, said in told:
        t.user(notification(call if names_call else None, said, interim=interim,
                            task_id=agent), origin="task-notification")
    t.write()
    [entry] = listing("claude", SESSION)["entries"]
    ended = entry["ended"]
    assert (None if ended is None else ended["status"]) == status


def test_a_notification_whose_status_says_running_is_not_an_end(roots):
    t = claude_turns(roots["claude"], 1)
    call = spawned(t, "a0190b0000000002", background=True)
    t.user(notification(call), origin="task-notification")
    t.user(notification(call, "running"), origin="task-notification")
    t.write()
    assert listing("claude", SESSION)["entries"][0]["ended"] is None


def test_a_resumed_subagents_notifications_name_its_task_under_another_call(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    t.user(notification(call, task_id=agent), origin="task-notification")
    resumed = t.request().tool_use("SendMessage", {"to": agent, "message": "go on"})
    t.user(notification(resumed, interim=True, task_id=agent), origin="task-notification")
    t.write()
    assert listing("claude", SESSION)["entries"][0]["ended"] is None

    t.user(notification(None, "failed", task_id=agent), origin="task-notification")
    t.flush()
    assert listing("claude", SESSION)["entries"][0]["ended"]["status"] == "failed"


#: The words Claude Code puts before the notifications it hands a subagent in one message.
PREAMBLE = ("[SYSTEM NOTIFICATION - NOT USER INPUT]\nThis is an automated background-task "
            "event, NOT a message from the user.\n\n")


def enqueued(t: ClaudeTranscript, text: str) -> int:
    """The line Claude Code writes when a notification is queued for the agent."""
    return t.add({"type": "queue-operation", "operation": "enqueue",
                  "timestamp": "2026-05-01T10:00:00.000Z", "sessionId": t.session_id,
                  "content": text})


def removed(t: ClaudeTranscript, text: str) -> int:
    """The line Claude Code writes when a queued notification leaves the queue."""
    return t.add({"type": "queue-operation", "operation": "remove",
                  "reason": "absorbed_mid_turn", "timestamp": "2026-05-01T10:00:01.000Z",
                  "sessionId": t.session_id, "content": text})


def attached(t: ClaudeTranscript, text: str) -> int:
    """A notification handed over while the agent is mid-turn: an attachment line."""
    return t.attachment({"type": "queued_command", "prompt": text,
                         "commandMode": "task-notification",
                         "origin": {"kind": "task-notification"}})


def resumed(t: ClaudeTranscript, agent: str) -> str:
    """A message to a subagent that had stopped, and the result saying it resumed it."""
    call = t.request().tool_use("SendMessage", {"to": agent, "message": "go on"})
    t.tool_result(call, json.dumps({"success": True, "message": "Resuming agent",
                                    "resumedAgentId": agent}),
                  toolUseResult={"success": True, "message": "Resuming agent",
                                 "resumedAgentId": agent, "revivedAgentId": agent})
    return call


def stopped(t: ClaudeTranscript, agent: str) -> str:
    """A `TaskStop` call naming a subagent's task, and its result."""
    call = t.request().tool_use("TaskStop", {"task_id": agent})
    t.tool_result(call, f"Successfully stopped task: {agent}",
                  toolUseResult={"message": f"Successfully stopped task: {agent}",
                                 "task_id": agent, "task_type": "local_agent",
                                 "command": "look"})
    return call


def ended_status(harness: str = "claude", session: str = SESSION) -> str | None:
    [entry] = listing(harness, session)["entries"]
    return None if entry["ended"] is None else entry["ended"]["status"]


# Each way a notification reaches the parent's transcript, alone: as a message, as an
# attachment, queued and then delivered as a message, queued and then delivered as an
# attachment with the queue's remove line before or after it.
_FORMS = {
    "message": lambda t, n: t.user(n, origin="task-notification", new_prompt=False),
    "attachment": attached,
    "queued, then a message": lambda t, n: (
        enqueued(t, n), t.user(n, origin="task-notification", new_prompt=False)),
    "queued, then an attachment": lambda t, n: (
        enqueued(t, n), attached(t, n), removed(t, n)),
    "queued, removed, then an attachment": lambda t, n: (
        enqueued(t, n), removed(t, n), attached(t, n)),
    "queued alone": enqueued,
}


@pytest.mark.parametrize("carry", list(_FORMS.values()), ids=list(_FORMS))
def test_a_notification_counts_in_each_line_that_carries_it(carry, roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    carry(t, notification(call, interim=True, task_id=agent))
    t.write()
    assert ended_status() is None

    carry(t, notification(None, "failed", task_id=agent))
    t.flush()
    assert ended_status() == "failed"


def test_a_notification_in_an_attachment_is_newer_than_one_in_an_earlier_message(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    t.user(notification(call, task_id=agent), origin="task-notification", new_prompt=False)
    attached(t, notification(None, interim=True, task_id=agent))
    t.write()
    assert ended_status() is None


def test_notifications_a_subagent_is_handed_after_a_preamble_each_count(roots):
    t = claude_turns(roots["claude"], 1)
    spawned(t, "a0190b00000000a1", background=False)
    middle = t.subagent("a0190b00000000a1")         # the same file, written on
    middle.lines = []
    middle.user("look")
    first = spawned(t, "a0190b0000000005", background=True, parent=middle)
    second = spawned(t, "a0190b0000000006", background=True, parent=middle)
    middle.user(PREAMBLE + notification(first, task_id="a0190b0000000005") + "\n"
                + notification(second, "killed", task_id="a0190b0000000006"),
                isMeta=True, new_prompt=False)
    t.write()

    entries = by_agent(listing("claude", SESSION))
    assert entries["a0190b0000000005"]["ended"]["status"] == "completed"
    assert entries["a0190b0000000006"]["ended"]["status"] == "killed"


def test_a_notification_quoted_in_text_or_in_another_ones_result_is_not_one(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    spawned(t, agent, background=True)
    t.user("the agent said " + notification(None, task_id=agent))
    quoted = notification(None, task_id=agent)
    t.user(notification(None, interim=True, task_id="a0190b00000000ff").replace(
        "<result>done</result>", f"<result>{quoted}\n{quoted}</result>"),
        origin="task-notification", new_prompt=False)
    t.write()
    assert ended_status() is None


# What follows a subagent's final notification, and what that leaves it.
_AFTER_THE_END = {
    "a resume": (["resume"], None),
    "a resume, then an interim notification": (["resume", "interim"], None),
    "a resume, then a final notification": (["resume", "final"], "failed"),
    "two resumes, each ended": (["resume", "final", "resume", "final"], "failed"),
}


@pytest.mark.parametrize("then,status", list(_AFTER_THE_END.values()),
                         ids=list(_AFTER_THE_END))
def test_a_resume_after_the_newest_notification_makes_a_subagent_run_again(
        then, status, roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    attached(t, notification(call, task_id=agent))
    for step in then:
        if step == "resume":
            resumed(t, agent)
        else:
            attached(t, notification(None, "failed", interim=step == "interim",
                                     task_id=agent))
    t.write()
    assert ended_status() == status


def test_a_foreground_subagent_resumed_after_its_result_runs_again(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000001"
    spawned(t, agent, background=False)
    resumed(t, agent)
    t.write()
    assert ended_status() is None


def test_a_notification_queued_before_a_resume_and_delivered_after_it_ends_nothing(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    final = notification(call, task_id=agent)
    enqueued(t, final)
    t.write()
    assert ended_status() == "completed"

    resumed(t, agent)                   # read on from where the first read stopped
    attached(t, final)
    removed(t, final)
    t.flush()
    assert ended_status() is None

    attached(t, notification(None, "failed", task_id=agent))
    t.flush()
    assert ended_status() == "failed"


def test_a_stop_after_a_notification_waiting_on_background_work_is_an_end(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    attached(t, notification(call, interim=True, task_id=agent))
    stopped(t, agent)
    t.write()
    assert ended_status() == "killed"


def test_a_resume_after_a_stop_makes_a_subagent_run_again(roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True)
    stopped(t, agent)
    resumed(t, agent)
    t.write()
    assert ended_status() is None

    attached(t, notification(call, "failed", task_id=agent))
    t.flush()
    assert ended_status() == "failed"


# Whether the sidecar says finished, what the parent's transcript holds after the
# launch, and the end that gives: the sidecar ends what the lines leave running,
# unless a resume came last.
_FINISHED = {
    "finished, a notification waiting on background work": (True, ["interim"], "sidecar"),
    "finished, nothing after the launch": (True, [], "sidecar"),
    "finished, waiting, then a resume": (True, ["interim", "resume"], None),
    "not finished, waiting": (False, ["interim"], None),
    "finished, a final notification": (True, ["final"], "completed"),
}


@pytest.mark.parametrize("finished,then,ended", list(_FINISHED.values()),
                         ids=list(_FINISHED))
def test_a_sidecar_that_says_finished_ends_a_subagent_the_lines_leave_running(
        finished, then, ended, roots):
    t = claude_turns(roots["claude"], 1)
    agent = "a0190b0000000002"
    call = spawned(t, agent, background=True, finished=finished)
    for step in then:
        if step == "resume":
            resumed(t, agent)
        else:
            attached(t, notification(call, interim=step == "interim", task_id=agent))
    t.write()
    [entry] = listing("claude", SESSION)["entries"]
    if ended == "sidecar":
        assert entry["ended"] == {"at": entry["last_at"], "status": None}
        assert entry["last_at"] is not None
    else:
        assert (None if entry["ended"] is None else entry["ended"]["status"]) == ended


def test_a_subagent_a_subagent_spawned_ends_where_its_spawner_says(roots):
    t = claude_turns(roots["claude"], 1)
    spawned(t, "a0190b00000000a1", background=False)
    middle = t.subagent("a0190b00000000a1")         # the same file, written on
    middle.lines = []
    middle.user("look")
    spawned(t, "a0190b0000000005", background=False, parent=middle)
    t.write()

    entries = by_agent(listing("claude", SESSION))
    assert entries["a0190b0000000005"]["ended"]["status"] == "completed"


def test_a_subagents_times_are_kept_and_its_spawner_is_read_on_as_it_grows(roots):
    from moxi_sessions import catalog as catalog_module

    catalog_module.reset()
    t = claude_turns(roots["claude"], 1)
    call = spawned(t, "a0190b0000000002", background=True)
    t.write()
    listing("claude", SESSION)
    cat = catalog_module.shared()
    reads = (cat.time_reads, cat.end_reads)
    kept = cat._ends[str(t.path)]

    listing("claude", SESSION)
    assert (cat.time_reads, cat.end_reads) == reads             # nothing changed

    t.user(notification(call), origin="task-notification")
    t.flush()
    [entry] = listing("claude", SESSION)["entries"]
    assert entry["ended"]["status"] == "completed"
    assert (cat.time_reads, cat.end_reads) == (reads[0], reads[1] + 1)
    assert cat._ends[str(t.path)].offset > kept.offset == kept.size
    catalog_module.reset()


def test_a_codex_child_ends_where_the_parent_rollout_says_it_completed(roots):
    r = codex_turns(roots["codex"], 1)
    for thread, completed in ((CHILD_THREAD, True), (THREAD[:-1] + "7", False)):
        child = r.spawn(thread, f"explore-{completed}", completed=completed)
        child.turn()
        child.user("explore")
        child.assistant("explored")
        child.write()
    r.write()

    entries = by_agent(listing("codex", THREAD))

    done = entries[CHILD_THREAD]
    assert done["ended"]["status"] == "completed" and done["ended"]["at"] is not None
    assert done["started"] is not None and done["last_at"] is not None
    assert entries[THREAD[:-1] + "7"]["ended"] is None


def test_an_opencode_child_has_times_and_no_end(roots):
    db, s = opencode_turns(roots["opencode"], 1)
    child = s.child(title="look into it")
    child.user("look")
    a = child.assistant()
    a.step(text="looked", input_tokens=5, output=3)
    a.complete()
    db.write()

    [entry] = listing("opencode", s.id)["entries"]

    assert entry["started"] is not None and entry["last_at"] is not None
    assert entry["ended"] is None


def test_a_codex_child_named_but_not_found_is_a_part_that_could_not_be_read(roots):
    r = codex_turns(roots["codex"], 1)
    r.spawn(CHILD_THREAD, "explore")
    r.write()
    body = listing("codex", THREAD)
    assert body["state"] == "unreadable" and CHILD_THREAD in body["reason"]
    assert body["unreadable_parts"][0]["where"] == CHILD_THREAD


# -- reads write nothing --------------------------------------------------------------------

def _tree(root: Path) -> dict[str, tuple[int, bytes]]:
    """Every file under `root` with its mtime and bytes, but SQLite's own `-wal` and
    `-shm` beside a database, which its connections make and remove."""
    return {str(p): (p.stat().st_mtime_ns, p.read_bytes())
            for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.endswith(("-wal", "-shm"))}


def test_a_read_writes_nothing(roots, tmp_path):
    t = claude_turns(roots["claude"], 2)
    t.subagent().assistant("x")
    t.write()
    codex_turns(roots["codex"], 2).write()
    db, s = opencode_turns(roots["opencode"], 2)
    db.write()
    before = _tree(tmp_path)
    for harness, session in (("claude", SESSION), ("codex", THREAD), ("opencode", s.id)):
        window(harness, session)
        window(harness, session, "&turns=1")
        listing(harness, session)
    window("claude", SESSION, "&agent=a0190b0000000001")
    assert _tree(tmp_path) == before


def test_the_page_states_its_group_and_order_among_the_pages():
    from moxi_sessions import module

    page_decl = module.COMPONENTS["page"]
    assert (page_decl["group"], page_decl["order"]) == ("daily", 20)


_OLDER_READS = ("session", "shells", "subagents", "window")


@pytest.fixture
def older(roots, tmp_path, own_config):
    older_dir = tmp_path / "older"
    write_config(own_config, f'[claude]\narchives = [{json.dumps(str(older_dir))}]\n')
    return older_dir


def _save_index(key, records):
    archived.sync_archives((key,))
    stamp = time.time()
    with closing(archived.connect()) as conn:
        assert archived.reserve_walk(conn, key, "seed", stamp)
        assert archived.write_batch(conn, key, "seed", records, len(records), stamp)
        archived.finish_walk(conn, key, "seed")


def _index_transcript(older_dir, transcript):
    key = archived.ArchiveKey("claude", str(older_dir))
    stamp = transcript.path.stat()
    _save_index(key, (archived.FileRecord(
        transcript.path.relative_to(older_dir).as_posix(), transcript.session_id,
        stamp.st_size, stamp.st_mtime_ns, started=10.0, name="A saved name",
    ),))


def _older_tree(root):
    stamps = {}
    for path in root.rglob("*"):
        stamp = path.stat()
        stamps[path.relative_to(root)] = (stamp.st_size, stamp.st_mtime_ns, stamp.st_ctime_ns)
    return stamps


def test_older_tree_detects_a_same_size_rewrite_with_unchanged_ctime(tmp_path, monkeypatch):
    transcript = tmp_path / "session.jsonl"
    transcript.write_bytes(b"old")
    initial = transcript.stat()
    stat = Path.stat

    def windows_stat(path, **kwargs):
        current = stat(path, **kwargs)
        if path != transcript:
            return current
        return SimpleNamespace(st_size=current.st_size, st_mtime_ns=current.st_mtime_ns,
                               st_ctime_ns=initial.st_ctime_ns)

    monkeypatch.setattr(Path, "stat", windows_stat)
    before = _older_tree(tmp_path)
    transcript.write_bytes(b"new")
    os.utime(transcript, ns=(initial.st_atime_ns, initial.st_mtime_ns - 10_000_000_000))

    assert _older_tree(tmp_path) != before


def _answers(root, **kwargs):
    return core_archives.ArchiveAnswer(root, ok=True)


@pytest.mark.parametrize("outcome", ["readable", "empty", "open error", "read error"])
def test_opening_an_older_session_marked_not_downloaded(older, monkeypatch, capsys, outcome):
    t = ClaudeTranscript(older)
    t.user("question")
    t.assistant("answer from the archive")
    t.title("Older session title")
    t.write()
    _index_transcript(older, t)
    monkeypatch.setattr(archivewalk, "_not_downloaded", lambda _: True)
    attempted = []

    class Unavailable(io.BytesIO):
        def read(self, size=-1):
            raise OSError(22, "Invalid argument")

    def open_transcript(path, *args, **kwargs):
        if not isinstance(path, (str, Path)) or Path(path) != t.path:
            return original_open(path, *args, **kwargs)
        attempted.append(path)
        if outcome == "open error":
            raise OSError(22, "Invalid argument")
        if outcome == "read error":
            return Unavailable()
        if outcome == "empty":
            return io.BytesIO()
        return original_open(path, *args, **kwargs)

    original_open = builtins.open
    monkeypatch.setattr(builtins, "open", open_transcript)
    query = f"harness=claude&session={t.session_id}&archived=1"
    words = (f"{t.path} is not on this disk. Download the file or make it available "
             "offline, then try again.")
    with core_archives.held_tests(stand_in=_answers):
        status, opened = get("/api/session", query)
        assert attempted
        attempted.clear()
        thread_status, thread = get("/api/window", query)
        assert attempted
        attempted.clear()
        exit_code = cli.main(["read", t.session_id, "--harness", "claude", "--json"])
        assert attempted
    out, err = capsys.readouterr()
    if outcome == "readable":
        assert status == thread_status == 200
        assert opened["name"] == "Older session title"
        assert opened["reply"]["text"] == "answer from the archive"
        assert "answer from the archive" in _texts(thread)
        assert exit_code == 0
        assert "answer from the archive" in _texts(json.loads(out))
    else:
        assert status == thread_status == 422
        assert opened["refused"] == thread["refused"] == words
        assert exit_code == 1 and out == ""
        assert f"moxi sessions read: {words}" in err.splitlines()


def test_older_routes_read_the_transcript_and_kept_shells_without_changing_the_older_tree(
        older, monkeypatch):
    t = claude_turns(older)
    sub = t.subagent("child1", description="Find the file")
    sub.user("where is the file?")
    sub.assistant("found it")
    output = t.path.parent / "task.output"
    req = t.request()
    call = req.tool_use("Bash", {"command": "true"})
    t.tool_result(call, f"Command running in background with ID: task. "
                  f"Output is being written to: {output}.",
                  toolUseResult={"backgroundTaskId": "task"})
    t.write()
    output.write_text("unkept output", encoding="utf-8")
    _index_transcript(older, t)
    monkeypatch.setattr(pagehandlers.shell_records, "_read_output",
                        lambda *_: pytest.fail("opened an unkept shell output"))
    before = _older_tree(older)
    query = f"harness=claude&session={t.session_id}&archived=1"
    with core_archives.held_tests(stand_in=_answers):
        body = read("/api/archived", "archived=1")
        assert body["count"] == 1 and body["rows"][0]["name"] == "A saved name"
        assert body["folders"][0]["state"] == "ready"
        assert body["folders"][0]["count"] == 1
        # A folder counts only the sessions the request's filters leave.
        assert read("/api/archived", "archived=1&find=no-such-session")["folders"][0]["count"] == 0
        assert _older_tree(older) == before

        thread = read("/api/window", query + "&turns=1")
        assert thread["archive_root"] == str(older) and thread["has_earlier"]
        earlier = read("/api/window", query + f"&turns=1&before={thread['before']}")
        assert _texts(earlier) != _texts(thread)
        assert _older_tree(older) == before

        body = read("/api/subagents", query)
        [child] = body["entries"]
        assert child["agent_id"] == "child1"
        assert "found it" in _texts(read("/api/window", query + "&agent=child1"))
        assert _older_tree(older) == before

        opened = read("/api/session", query)
        assert opened["held_in"] == "archive" and opened["resume"] is None
        assert opened["archive_root"] == str(older) and opened["recent"] is False
        assert _older_tree(older) == before

        [shell] = read("/api/shells", query)["entries"]
        assert shell["command"] == "true" and shell["tail"] is None
        assert _older_tree(older) == before


def test_plain_requests_and_invalid_ids_never_ask_an_archive(older, monkeypatch):
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)

    def unexpected(*args, **kwargs):
        pytest.fail("asked an archive")

    monkeypatch.setattr(pagehandlers, "_archive_keys", unexpected)
    monkeypatch.setattr(pagehandlers.archives, "archive_answers", unexpected)
    monkeypatch.setattr(pagehandlers.archivewalk, "start_due", unexpected)
    read("/api/list")
    assert get("/api/archived")[0] == 400
    for path in _OLDER_READS:
        assert get(f"/api/{path}", f"harness=claude&session={t.session_id}")[0] == 422
        for name in ("..", "a..b", "a%2Fb", "a%5Cb", "C%3Aid"):
            assert "is not a session" in refused(
                f"/api/{path}", f"harness=claude&session={name}&archived=1")


@pytest.mark.parametrize("empty", [False, True])
def test_offline_archive_says_whether_the_index_has_the_session(older, empty):
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)

    def answer(root, **kwargs):
        return core_archives.ArchiveAnswer(root, ok=empty, empty=empty)

    query = f"harness=claude&session={t.session_id}&archived=1"
    with core_archives.held_tests(stand_in=answer):
        assert refused("/api/window", query) == (
            f"{older} isn't answering. The session is kept there; try again when it is back.")
        unknown = refused("/api/window", "harness=claude&session=unknown&archived=1")
        assert "no claude session unknown was found" in unknown
        assert f"{older} isn't answering, so Moxi couldn't look there." in unknown


@pytest.mark.parametrize("empty", [False, True])
def test_with_state_an_offline_archive_is_offline_with_the_refusals_words(older, empty):
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)

    def answer(root, **kwargs):
        return core_archives.ArchiveAnswer(root, ok=empty, empty=empty)

    query = f"harness=claude&session={t.session_id}&archived=1&with_state=1"
    with core_archives.held_tests(stand_in=answer):
        kept = read("/api/window", query)
        unknown = read("/api/window", "harness=claude&session=unknown&archived=1&with_state=1")
    assert kept["state"] == "offline" and "records" not in kept
    assert kept["line"] == (
        f"{older} isn't answering. The session is kept there; try again when it is back.")
    assert unknown["state"] == "offline"
    assert f"{older} isn't answering, so Moxi couldn't look there." in unknown["line"]


def test_with_state_an_archived_session_is_shown_and_one_nowhere_is_missing(older, roots):
    roots["claude"].mkdir(parents=True)
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)
    with core_archives.held_tests(stand_in=_answers):
        shown = read("/api/window", f"harness=claude&session={t.session_id}&archived=1"
                     "&with_state=1")
        missing = read("/api/window", "harness=claude&session=unknown&archived=1&with_state=1")
    assert shown["state"] == "shown" and shown["archive_root"] == str(older)
    assert _texts(shown) and "line" not in shown
    assert missing["state"] == "missing" and missing["line"] == pagehandlers.MISSING_LINE


def test_with_state_an_unreadable_live_root_and_no_archive_holding_it_is_unreadable(
        older, roots):
    why = _unlistable(roots["claude"])
    older.mkdir()
    query = "harness=claude&session=unknown&archived=1"
    with core_archives.held_tests(stand_in=_answers):
        said = refused("/api/window", query)
        body = read("/api/window", query + "&with_state=1")
    assert said.startswith("no claude session unknown was found (") and why not in said
    assert body["state"] == "unreadable" and body["line"] == why and "records" not in body

    def offline(root, **kwargs):
        return core_archives.ArchiveAnswer(root, ok=False)

    with core_archives.held_tests(stand_in=offline):
        body = read("/api/window", query + "&with_state=1")
    assert body["state"] == "offline"
    assert f"{older} isn't answering, so Moxi couldn't look there." in body["line"]


def test_with_state_an_unreadable_live_root_opens_what_an_archive_holds(older, roots):
    _unlistable(roots["claude"])
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)
    with core_archives.held_tests(stand_in=_answers):
        shown = read("/api/window", f"harness=claude&session={t.session_id}&archived=1"
                     "&with_state=1")
    assert shown["state"] == "shown" and shown["archive_root"] == str(older)
    assert _texts(shown) and "line" not in shown


def test_archived_list_passes_shared_prompt_matches(older, monkeypatch):
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)

    def ask(text, *, started):
        assert text == "prompt only"
        return typedfind.Found({("claude", t.session_id): (10.0, "the prompt only")},
                               is_late=False, finds_typed=True)

    monkeypatch.setattr(typedfind.shared(), "find", ask)
    [row] = read("/api/archived", "archived=1&typed=1&find=prompt+only")["rows"]
    assert row["typed"] == {"at": 10.0, "text": "the prompt only"}
    assert read("/api/archived", "archived=1&find=prompt+only")["rows"] == []


def test_a_late_projects_lookup_names_no_place_of_older_sessions(older, tmp_path, monkeypatch):
    work = tmp_path / "work" / "atlas"
    work.mkdir(parents=True)
    key = archived.ArchiveKey("claude", str(older))
    _save_index(key, (archived.FileRecord("p/old.jsonl", "old", 100, 1, work_dir=str(work),
                                          work_dir_exists=True, complete=True),))
    real = pagehandlers.archivepool.shared.read

    async def late(cache_key, root, work, *, deadline):
        if cache_key[0] == "filter projects":
            raise pagehandlers.archivepool.Slow(root)
        return await real(cache_key, root, work, deadline=deadline)

    monkeypatch.setattr(pagehandlers.archivepool.shared, "read", late)
    monkeypatch.setattr(pagehandlers.archivewalk, "start_due", lambda keys: None)
    text = refused("/api/archived", "archived=1&project=atlas")
    assert text == ("Moxi couldn't look up the projects of the older sessions in time. "
                    "Try again in a moment.")
    assert str(older) not in text


def test_an_unreadable_archive_index_refuses_the_archive_list_only(older, monkeypatch):
    def busy(keys):
        raise sqlite3.OperationalError("busy")

    monkeypatch.setattr(pagehandlers.archivewalk, "start_due", busy)
    assert "couldn't read its list of older sessions" in refused("/api/archived", "archived=1")
    assert read("/api/list")["total"] == 0


@pytest.mark.parametrize("held_at", ["answer", "probe", "read"])
def test_four_older_reads_leave_every_live_route_free_and_the_fifth_waits(
        older, roots, monkeypatch, held_at):
    from moxi_sessions import archivepool, find as finding

    pool = archivepool.Pool(wait_s=0.9)
    monkeypatch.setattr(archivepool, "shared", pool)
    live_catalog = catalog.Catalog()
    monkeypatch.setattr(catalog, "shared", lambda: live_catalog)
    old = claude_turns(older)
    old.write()
    _index_transcript(older, old)
    live = ClaudeTranscript(roots["claude"], session_id="0190b000-0000-7000-8000-00000000c1a1")
    live.user("still here")
    live.assistant("still answering")
    live.write()
    now_query = f"harness=claude&session={live.session_id}"
    old_query = f"harness=claude&session={old.session_id}&archived=1"
    live_paths = [("/api/list", "")] + [(f"/api/{route}", now_query) for route in _OLDER_READS]
    all_held, release = threading.Event(), threading.Event()
    calls = []
    lock = threading.Lock()

    def hold():
        with lock:
            calls.append(threading.current_thread())
            if len(calls) == 4:
                all_held.set()
        assert release.wait(0.95), "archive reader was never released"

    def answer(path, **kwargs):
        if held_at == "answer":
            hold()
            return core_archives.ArchiveAnswer(path, ok=False, reason="no answer")
        return _answers(path)

    def pause(obj, name, is_older):
        method = getattr(obj, name)

        def wrapped(*args, **kwargs):
            if is_older(*args):
                hold()
            return method(*args, **kwargs)

        monkeypatch.setattr(obj, name, wrapped)

    if held_at == "probe":
        pause(finding, "_probe_one", lambda _, target, __: target.path == older)
    if held_at == "read":
        def old_source(source):
            return Path(source.path).is_relative_to(older)

        pause(pagehandlers, "read_window", old_source)
        pause(pagehandlers, "_listing", old_source)
        pause(catalog.Catalog, "details", lambda _, entry: old_source(entry.listed.source))
        pause(pagehandlers.shell_records.ShellCatalog, "_scan",
              lambda _, source: old_source(source))

    async def exercise():
        app = served()
        baseline = [await _send(app, *request) for request in live_paths]
        assert all(status == 200 for status, _ in baseline), baseline
        requests = [asyncio.create_task(_send(app, f"/api/{route}", old_query))
                    for route in _OLDER_READS]
        try:
            assert await asyncio.to_thread(all_held.wait, 0.7), "four archive reads did not start"
            waiting = asyncio.Event()
            read_pool = pool.read

            async def queue(*args, **kwargs):
                waiting.set()
                return await read_pool(*args, **kwargs)

            monkeypatch.setattr(pool, "read", queue)
            fifth = asyncio.create_task(_send(app, "/api/window", old_query + "&turns=1"))
            requests.append(fifth)
            await asyncio.wait_for(waiting.wait(), 0.5)
            assert len(calls) == 4
            assert all(worker.daemon for worker in calls)
            actual = await asyncio.wait_for(
                asyncio.gather(*(_send(app, *request) for request in live_paths)), 0.3)
            for (status, body), (_, original) in zip(actual, baseline, strict=True):
                assert status == 200, body
                body.pop("now", None)
                original.pop("now", None)
                assert body == original
            assert not fifth.done()
        finally:
            release.set()
            results = await asyncio.wait_for(asyncio.gather(*requests), 0.9)
        assert len(calls) == 5 and len(set(calls)) == 4
        expected = 422 if held_at == "answer" else 200
        assert [status for status, _ in results] == [expected] * 5

    with core_archives.held_tests(stand_in=answer):
        asyncio.run(exercise())


def test_timed_out_archive_read_joins_the_late_answer(older, monkeypatch):
    from moxi_sessions import archivepool

    pool = archivepool.Pool(wait_s=0.25)
    monkeypatch.setattr(archivepool, "shared", pool)
    t = claude_turns(older)
    t.write()
    _index_transcript(older, t)
    release = threading.Event()
    calls = []
    original = pagehandlers.read_window

    def read_late(*args, **kwargs):
        calls.append(args[0])
        assert release.wait(0.9), "archive reader was never released"
        return original(*args, **kwargs)

    monkeypatch.setattr(pagehandlers, "read_window", read_late)
    query = f"harness=claude&session={t.session_id}&archived=1"
    with core_archives.held_tests(stand_in=_answers):
        try:
            assert refused("/api/window", query) == (
                f"{older} is slow to answer. Try again in a moment.")
            assert len(calls) == 1
        finally:
            release.set()
        assert read("/api/window", query)["archive_root"] == str(older)
        assert read("/api/window", query)["archive_root"] == str(older)
        assert len(calls) == 1


@pytest.mark.timed
@pytest.mark.parametrize("held", [False, True])
def test_ten_thousand_older_rows_are_listed_and_found_within_three_tenths(
        older, roots, monkeypatch, held, timed_reading):
    t = claude_turns(roots["claude"])
    t.write()
    clock = [10.0]
    cat = catalog.Catalog(clock=lambda: clock[0])
    cat.gather()
    monkeypatch.setattr(catalog, "shared", lambda: cat)
    key = archived.ArchiveKey("claude", str(older))
    records = [archived.FileRecord(f"project/old-{n}.jsonl", f"old-{n}", 100, n,
                                   started=float(n), name="old needle")
               for n in range(9_999)]
    records.append(archived.FileRecord("project/live-copy.jsonl", t.session_id, 100, 0,
                                      started=1.0, name="old needle"))
    _save_index(key, records)
    started, release, finished = threading.Event(), threading.Event(), threading.Event()
    if held:
        clock[0] += 61.0
        gather = cat.gather

        def wait():
            started.set()
            try:
                assert release.wait(0.95), "live gather was never released"
                return gather()
            finally:
                finished.set()

        monkeypatch.setattr(cat, "gather", wait)

    async def exercise():
        app = served()
        readings = []
        for find in ("", "&find=needle"):
            before = time.perf_counter()
            status, body = await _send(app, "/api/archived", "archived=1" + find)
            elapsed_s = time.perf_counter() - before
            readings.append(elapsed_s)
            assert status == 200, body
            assert elapsed_s < 0.3, f"older sessions took {elapsed_s:.3f}s"
            assert body["count"] == 9_999 and len(body["rows"]) == 30
            assert body["rows"][0]["session"] == "old-9998"
        return readings

    try:
        listed_s, found_s = asyncio.run(exercise())
        print(f"/api/archived: list {listed_s:.3f}s, find {found_s:.3f}s (live gather held: {held})")
        timed_reading(max(listed_s, found_s), 0.3, "s")
        assert started.is_set() == held
        assert not finished.is_set()
    finally:
        release.set()
        if started.is_set():
            assert finished.wait(0.8), "live gather did not finish"


def test_the_page_is_a_paired_phones_and_its_phone_screen_needs_turns():
    from moxi_sessions import module

    assert module.COMPONENTS["page"]["phone_needs"] == ["turns"]
    for name in ("window", "project-facts", "session-facts"):
        assert "phone_needs" not in module.COMPONENTS[name], name
    # sessions' own part of it: one gateway read that is no stream.
    own = [r for r in LB.export(page.PAGE)["routes"] if r["gateway"]]
    assert [(r["path"], r["kind"], r["stream"]) for r in own] == [("/api/phone", "read", False)]


def test_turns_gateway_carries_what_the_phone_screen_reads_and_answers_with():
    turns_page = pytest.importorskip("moxi_turns.page", reason="turns is not installed")
    found = {r["path"]: r for r in LB.export(turns_page.PAGE)["routes"]}
    for path in ("/api/interactions", "/api/chat"):
        route = found[path]
        assert (route["gateway"], route["kind"], route["stream"]) == (True, "read", False), path
    answer = found["/api/answer-phone"]
    assert (answer["gateway"], answer["kind"], answer["confirmed"]) == (True, "act", True)
