"""The launcher's page server in process, through loopback's strict app, and the launcher
without the UI.

Loopback is reached as the page reaches it, through `moxi.modules.load`: the launcher's
distribution doesn't require it, so its tests don't import it either. The app runs behind
`guard` with an upstream profile, as the runner serves it, with strict projection, so a
handler that sends a key its route doesn't declare, or a null its route doesn't allow,
fails here.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from moxi import modules
from moxi import proc
from moxi_dev.testing import time_settings

from moxi_dev.testing import toml_string

from moxi_launcher import (catalog, children, first, listing, names, page, pagehandlers, presets,
                           slots, store, targets)

ROOT = Path(__file__).resolve().parents[1]
#: Where the web build writes the page's assets.
WEB = ROOT / "src" / "moxi_launcher" / "web"
TOKEN = "T" * 43
SERVER_ID = "0123456789abcdef0123456789abcdef"
PORT = 4321
SID = "5f6e7d8c-9b0a-4c1d-8e2f-3a4b5c6d7e8f"
ROUTES = [
    # keep-sorted start
    "/api/accounts",
    "/api/agent-names",
    "/api/agents",
    "/api/agents-dir",
    "/api/catalog",
    "/api/child-attachment",
    "/api/child-preset",
    "/api/child-preset-remove",
    "/api/cloud-notes",
    "/api/cloud-start",
    "/api/ended",
    "/api/events",
    "/api/form",
    "/api/last",
    "/api/launch",
    "/api/launches",
    "/api/name",
    "/api/new-agent",
    "/api/places",
    "/api/preset",
    "/api/preset-remove",
    "/api/presets",
    "/api/preview",
    "/api/queue",
    "/api/queue-hold",
    "/api/queue-job",
    "/api/queue-release",
    "/api/queue-remove",
    "/api/queue-tick",
    "/api/recent",
    "/api/recents",
    "/api/resume",
    "/api/run-sessions",
    "/api/running",
    "/api/runs",
    "/api/sessions",
    "/api/start-count",
    "/api/start-texts",
    "/api/state",
    "/api/targets",
    "/api/title",
    # keep-sorted end
]
#: Keys no answer of the page may declare, at any depth: an environment, a launch's
#: recorded values, argv or brief, and a process's facts. The opened job's `brief` in
#: `/api/queue-job` is the one deliberate exception: it is shown only after the user opens
#: a queued job.
NEVER_SENT = {"env", "env_json", "base_env", "base_env_json", "environ", "brief",
              "values_json", "argv_json", "pid", "pid_started", "endpoint", "pane_id", "job"}


def loopback():
    found = modules.load("ui", interface=3)
    assert found.ok, found.reason
    return found.api.loopback


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew, and reads no module as installed unless it
    says so."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(slots, "links", lambda name: False)


def installed(monkeypatch, *names):
    monkeypatch.setattr(slots, "links", lambda name: name in names)


# --- driving the app ----------------------------------------------------------------------

def served():
    lb = loopback()
    inner = lb.app(page.PAGE, module="launcher", server_id=SERVER_ID, strict=True)
    profile = lb.upstream(lb.build_table(page.PAGE)[0], token=TOKEN, port=PORT)
    return lb.guard(inner, lambda: profile)


async def _send(app, method: str, path: str, query: bytes, body: bytes | None):
    headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())]
    if body is not None:
        headers.append((b"content-type", b"application/json"))
    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": method,
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": query, "headers": headers, "state": {},
    }
    sent = {"status": 0, "body": b""}
    asked = [False]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": body or b"", "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await app(scope, receive, send)
    return sent["status"], sent["body"]


def get(path: str, query: str = "", app=None) -> tuple[int, dict | None, bytes]:
    status, raw = asyncio.run(_send(app or served(), "GET", path, query.encode(), None))
    return status, json.loads(raw) if raw else None, raw


def post(path: str, body: dict, app=None) -> tuple[int, dict | None]:
    data = json.dumps(body).encode()
    status, raw = asyncio.run(_send(app or served(), "POST", path, b"", data))
    return status, json.loads(raw) if raw else None


def keys(shape, out=None) -> dict[str, set]:
    """Every key `shape` declares at any depth, with the marks it carries."""
    out = {} if out is None else out
    items = shape.items
    if isinstance(items, loopback().Out):
        keys(items, out)
    elif items is not None:
        for key, sub in items.items():
            out.setdefault(key, set()).add(sub.mark)
            keys(sub, out)
    return out


def declared_by_route() -> dict[str, dict[str, set]]:
    lb = loopback()
    found: dict[str, dict[str, set]] = {}
    for route in page.PAGE.routes:
        if route.returns:
            route_found: dict[str, set] = {}
            keys(lb.Out("table", items=route.returns), out=route_found)
            found[route.path] = route_found
        for topic, shape in (route.topics or {}).items():
            topic_found: dict[str, set] = {}
            keys(shape, out=topic_found)
            found[f"{route.path} topic {topic}"] = topic_found
    return found


def declared() -> dict[str, set]:
    found: dict[str, set] = {}
    for route_found in declared_by_route().values():
        for key, marks in route_found.items():
            found.setdefault(key, set()).update(marks)
    return found


def assert_no_forbidden_answer_keys(found: dict[str, dict[str, set]]) -> None:
    for route, route_found in found.items():
        allowed = {"brief"} if route == "/api/queue-job" else set()
        assert not (set(route_found) & (NEVER_SENT - allowed)), route


# --- the table ------------------------------------------------------------------------------

def test_the_gate_matrix_passes():
    assert loopback().gate_matrix(page.PAGE)


def test_the_page_declares_every_route_and_only_the_running_launches_for_the_gateway():
    exported = loopback().export(page.PAGE)
    routes = {route["path"]: route for route in exported["routes"]}
    assert list(routes) == ROUTES
    assert {p for p, r in routes.items() if r["kind"] == "act"} == {
        # keep-sorted start
        "/api/child-attachment",
        "/api/child-preset",
        "/api/child-preset-remove",
        "/api/cloud-start",
        "/api/launch",
        "/api/new-agent",
        "/api/preset",
        "/api/preset-remove",
        "/api/preview",
        "/api/queue-hold",
        "/api/queue-release",
        "/api/queue-remove",
        "/api/queue-tick",
        "/api/resume",
        "/api/start-count",
        "/api/title",
        # keep-sorted end
    }
    assert [p for p, r in routes.items() if r["gateway"]] == ["/api/running"]
    assert [p for p, r in routes.items() if r["stream"]] == ["/api/events"]
    assert list(routes["/api/events"]["topics"]) == ["sessions", "launches", "running",
                                                       "queue"]
    assert routes["/api/launches"]["query"]["request"]["type"] == "string"
    assert page.PAGE.idle_s == 300 and page.PAGE.health is None


def test_the_docstring_lists_the_table_paths_in_the_table_order():
    listed = [line.split()[1] for line in page.__doc__.splitlines()
              if line.lstrip().startswith(("GET ", "POST "))]
    exported = loopback().export(page.PAGE)
    assert listed == [route["path"] for route in exported["routes"]]


def test_the_removed_keep_warm_route_is_not_found():
    status, _ = asyncio.run(_send(served(), "POST", "/api/keep-warm", b"",
                                  b'{"request_id":"r1"}'))
    assert status == 404


def test_the_export_lists_the_built_assets():
    exported = loopback().export(page.PAGE)
    assert exported["assets"] == ["agents.js", "build-stamp.txt", "launch-names.js",
                                  "launches.js", "panel-feed.js", "project-facts.js", "prompt.js",
                                  "queue-row.js", "queue.js", "recent-sessions.js",
                                  "running.js", "session-pin.js", "sessions.js",
                                  "state.js", "tools.js"]


def test_no_answer_declares_an_env_a_brief_or_a_process():
    assert_no_forbidden_answer_keys(declared_by_route())


def test_a_brief_on_another_route_fails_the_no_answer_guard():
    found = declared_by_route()
    found["/api/launches"]["brief"] = set()
    with pytest.raises(AssertionError, match="/api/launches"):
        assert_no_forbidden_answer_keys(found)


def test_paths_are_marked_path_and_what_may_hold_the_brief_redact():
    found = declared()
    assert found["cwd"] == {"path"} and found["handoff_path"] == {"path"}
    preview = page.PAGE.routes[ROUTES.index("/api/preview")].returns
    assert preview["argv"].items.mark == "redact"
    assert preview["first_turn"].mark == "redact" and preview["command"].mark == "redact"


def test_a_launch_request_takes_every_settable_catalog_key_and_no_other():
    settable = {row.name: row for rows in (catalog.launcher(), catalog.load("claude"),
                                           catalog.load("codex"), catalog.load("copilot"),
                                           catalog.load("grok"),
                                           catalog.load("muse"), catalog.load("antigravity"),
                                           catalog.load("opencode"), catalog.load("pi"))
                for row in rows if row.settable}
    assert set(page.VALUES) == set(settable)
    assert {"model_auto_compact_token_limit", "model_context_window", "resume",
            "session_id", "skip_git_check", "update_check"}.isdisjoint(page.VALUES)
    for name, item in page.VALUES.items():
        many = settable[name].type == "list" or settable[name].repeatable
        assert item.type == ("list" if many else "string") and not item.required, name
    status, said = post("/api/preview", {"values": {"model": "opus", "nope": "x"}})
    assert (status, said) == (400, {"error": "unknown key: values.nope"})


# --- /api/accounts ------------------------------------------------------------------------

def test_accounts_route_lists_accounts_and_carries_signin_state_from_usage(
        tmp_path, monkeypatch):
    import moxi.config

    backup = tmp_path / "backup"
    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default"},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(backup), "default": True},
    ], by="test")

    status, said, _ = get("/api/accounts", "harness=claude")
    assert status == 200 and said["state"] == "up"
    assert said["accounts"] == [
        {"id": "main", "harness": "claude", "name": "Main", "default": False,
         "configured": True, "signin_state": None, "signin_reason": None},
        {"id": "backup", "harness": "claude", "name": "Backup", "default": True,
         "configured": True, "signin_state": None, "signin_reason": None},
    ]

    installed(monkeypatch, "usage")
    from types import SimpleNamespace

    fake_usage = SimpleNamespace(
        signin_states=lambda *, harness=None: {
            "main": SimpleNamespace(state="signed-out", reason=None),
            "backup": SimpleNamespace(state="signed-in", reason=None),
        })
    real_load = modules.load

    def fake_load(name, **kwargs):
        if name == "usage" and kwargs.get("interface") == 15:
            return SimpleNamespace(ok=True, api=fake_usage, state=modules.PRESENT)
        return real_load(name, **kwargs)

    monkeypatch.setattr(modules, "load", fake_load)
    status, said, _ = get("/api/accounts", "harness=claude")
    assert status == 200 and said["state"] == "up"
    assert [(row["id"], row["signin_state"]) for row in said["accounts"]] == [
        ("main", "signed-out"), ("backup", "signed-in")]


# --- /api/catalog -------------------------------------------------------------------------

def catalog_answer() -> dict[str, list[dict]]:
    status, said, _ = get("/api/catalog")
    assert status == 200 and said["state"] == "up" and said["detail"] is None
    assert all(set(harness) == {"name", "fields", "child"}
               for harness in said["harnesses"])
    return {h["name"]: {f["name"]: f for f in h["fields"]} for h in said["harnesses"]}


def test_the_catalog_gives_each_harness_the_launcher_rows_then_its_own():
    answer = catalog_answer()
    assert list(answer) == ["antigravity", "claude", "codex", "copilot", "grok", "muse", "opencode", "pi"]
    want = [row.name for row in (*catalog.launcher(), *catalog.load("claude")) if row.settable]
    assert list(answer["claude"]) == want
    assert "resume" not in answer["claude"] and "skip_git_check" not in answer["codex"]
    assert "search" in answer["codex"] and "search" not in answer["claude"]


def test_the_catalog_offers_pi_with_its_rows():
    status, said, _ = get("/api/catalog")
    assert status == 200 and list(said["harness_names"]) == list(catalog.HARNESSES)
    assert said["harness_names"]["pi"] == "Pi"
    pi = next(harness for harness in said["harnesses"] if harness["name"] == "pi")
    fields = {field["name"]: field for field in pi["fields"]}
    own = [row.name for row in catalog.load("pi") if row.settable]
    assert own == ["model", "thinking", "tools", "exclude_tools", "context_files",
                   "skill_discovery", "prompt_templates", "mcp", "session_dir", "trust_cwd"]
    assert list(fields)[-len(own):] == own
    assert fields["thinking"]["values"] == [
        "off", "minimal", "low", "medium", "high", "xhigh", "max"]
    assert (fields["tools"]["flag"], fields["exclude_tools"]["flag"]) == (
        "--tools", "--exclude-tools")
    for name in ("context_files", "skill_discovery", "prompt_templates", "mcp"):
        assert fields[name]["type"] == "bool" and fields[name]["default"] == "true"


def catalog_children() -> dict[str, dict | None]:
    status, said, _ = get("/api/catalog")
    assert status == 200 and said["state"] == "up"
    return {h["name"]: h["child"] for h in said["harnesses"]}


def runs_no_child(harness: str) -> bool:
    """Whether the child checker refuses a child on `harness` for the harness alone."""
    problems = children.check_child_problems(
        "kid", {"route": "subagent"}, harness, available=lambda _: True,
        conditions=lambda _: True)
    return any(p.code == "child-needs" and "cannot run on" in p.problem for p in problems)


def test_the_catalog_sends_no_child_form_for_a_harness_that_runs_no_children():
    child = catalog_children()
    assert child["codex"] is None and runs_no_child("codex")
    assert child["claude"]["definition_fields"] and not runs_no_child("claude")


def test_the_catalog_and_the_child_checker_read_one_list_of_harnesses_without_children(
        monkeypatch):
    monkeypatch.setattr(children, "NO_CHILDREN", frozenset({"grok"}))
    child = catalog_children()
    assert child["grok"] is None and runs_no_child("grok")
    assert child["codex"] is not None and not runs_no_child("codex")


def test_the_catalog_sends_the_keys_a_child_takes_whatever_harness_runs_no_children():
    status, said, _ = get("/api/catalog")
    assert status == 200
    keys = said["child_keys"]
    assert [f["name"] for f in keys["definition_fields"]] == list(children.KEYS)
    assert [f["name"] for f in keys["report_fields"]] == list(children.REPORT_KEYS)
    claude = catalog_children()["claude"]
    assert keys["definition_fields"] == claude["definition_fields"]
    assert keys["report_fields"] == claude["report_fields"]

    definitions = {field["name"]: field for field in keys["definition_fields"]}
    reports = {field["name"]: field for field in keys["report_fields"]}
    assert definitions["report_grace_s"]["default"] == "60"
    assert definitions["late_report"]["values"] == [
        "at-once", "next-prompt", "log", "wake"]
    assert reports["checklist"]["type"] == "list"
    assert "assumptions and claims" in reports["checklist"]["doc"]
    assert "parent replies are fed" in reports["checklist"]["doc"]
    assert reports["stream_findings"]["default"] == "false"
    assert reports["group_by_topic"]["default"] == "false"
    assert "stream_findings" in reports["group_by_topic"]["doc"]
    assert reports["at_limit"]["values"] == ["checked", "as-is"]


def test_a_catalog_row_is_spelled_as_the_command_line_spells_it():
    claude = catalog_answer()["claude"]
    assert claude["scratch"]["default"] == "false" and claude["scratch"]["type"] == "bool"
    assert claude["harness"]["default"] == "claude"
    assert claude["harness"]["values"] == [
        "antigravity", "claude", "codex", "copilot", "grok", "muse", "opencode", "pi"]
    assert claude["cwd"]["default"] is None and claude["cwd"]["type"] == "path"
    assert claude["add_dir"]["default"] is None and claude["add_dir"]["value_items"] is None
    assert claude["add_dir"]["repeatable"] is True
    assert claude["permission_mode"]["flag"] == "--permission-mode"
    assert claude["permission_mode"]["posture"] is True
    assert claude["remote_control"]["optional_value"] is True
    assert claude["remote_control"]["default"] is None


def test_a_row_this_install_does_not_offer_is_drawn_off_with_the_launchers_reason():
    claude = catalog_answer()["claude"]
    assert claude["director"]["requires"] == "comms"
    assert claude["director"]["needs_absent"] is True
    assert claude["director"]["note"] == "director needs comms"
    # A row needing several modules names none to the form; its note says which is absent.
    assert claude["keep_warm"]["requires"] is None
    assert claude["keep_warm"]["note"] == "keep_warm needs turns"
    assert claude["model"]["needs_absent"] is False and claude["model"]["note"] is None


def test_an_enum_value_this_install_does_not_offer_is_left_out_with_a_note(monkeypatch):
    installed(monkeypatch, "comms", "turns", "usage")
    claude = catalog_answer()["claude"]
    assert claude["director"]["needs_absent"] is False and claude["director"]["note"] is None
    limit = claude["recycle_at_limit"]
    assert limit["needs_absent"] is False
    assert limit["values"] == ["off"]
    assert limit["note"] == ("relaunch is not offered here: relaunch at limit needs slots "
                             "and a slot launch")


#: The plain harnesses whose named launch runs in its own terminal behind comms' wrapper.
NAMED_IN_TERMINAL = ("grok", "muse")

#: Every module a row of a shipped catalog may need, as an install with all of them has.
EVERY_LINK = ("cache", "comms", "projects", "slots", "turns", "usage")


#: The rows a launch on `acp` answers for apart from the harness's other targets, for a
#: shipped harness whose `acp` mode links comms: the comms rows, and the start posture and
#: instructions a plain launch carries there, including the writing skill.
ACP_ROWS = ("comms_tools", "director", "headless_exit", "identity", "instructions",
            "instructions_file", "posture", "scope", "steered_by", "takes_policy_directors",
            "writing_skill")


@pytest.mark.parametrize("links", [(), EVERY_LINK])
def test_every_shipped_harness_answers_alike_on_each_target_but_a_named_acp_launch(
        monkeypatch, links):
    installed(monkeypatch, *links)
    answer = catalog_answer()
    for harness, fields in answer.items():
        differs = {name: tuple(f["targets"]) for name, f in fields.items() if f["targets"]}
        named_acp = "comms" in (catalog.linked(harness, "acp") or ())
        if harness in NAMED_IN_TERMINAL:
            # The same rows answer for a named launch in the tool's own terminal or a slot.
            assert set(differs) <= set(ACP_ROWS), harness
            assert "comms" not in links or set(differs) == set(ACP_ROWS), harness
            assert all(by == ("acp", "slot", "terminal") for by in differs.values()), harness
            continue
        assert differs == ({name: ("acp",) for name in ACP_ROWS} if named_acp else {}), harness
    assert [h for h in answer if "comms" in (catalog.linked(h, "acp") or ())
            and catalog.plain(h)] == ["antigravity", "grok", "muse"]
    assert all(not f["targets"] for child in catalog_children().values() if child
               for f in child["definition_fields"])


#: A launcher row that needs comms and that a plain launch carries: the toy's `acp` mode
#: takes it, and its other modes don't.
POLICY = "takes_policy_directors"


def toy_acp(monkeypatch):
    """The toy plain harness with an `acp` mode whose `links` add comms, with comms,
    projects, slots and turns installed."""
    import launcher_plain_kit as kit
    from test_catalog_fields import ACP_MODE

    kit.install(monkeypatch, meta=ACP_MODE)
    monkeypatch.setattr(presets, "acp_profile", lambda _harness: object())
    monkeypatch.setattr(presets, "acp_host", lambda: "acp-host")
    installed(monkeypatch, "comms", "projects", "slots", "turns")


def test_a_field_keeps_its_own_answer_and_names_each_target_whose_answer_differs(monkeypatch):
    toy_acp(monkeypatch)
    fields = {f["name"]: f for f in pagehandlers.fields("toy", slots.links)}
    takes = fields[POLICY]
    assert (takes["needs_absent"], takes["shown"], takes["note"]) == (
        True, False, f"{POLICY} is not taken by toy launches")
    assert takes["targets"] == {"acp": {"needs_absent": False, "shown": True, "note": None}}
    assert fields["model"]["targets"] == {} and fields["model"]["needs_absent"] is False
    # A comms row the plain composer carries on acp alone is offered there.
    assert fields["director"]["needs_absent"] is True
    assert {target: there["needs_absent"] for target, there in fields["director"]["targets"].items()} == {
        "acp": False}
    # One it carries on no target is refused on each alike.
    assert fields["skills"]["needs_absent"] is True and fields["skills"]["targets"] == {}


def test_a_harness_whose_modes_name_no_links_sends_no_target_answer(monkeypatch):
    import launcher_plain_kit as kit

    kit.install(monkeypatch)
    installed(monkeypatch, "comms", "projects", "slots", "turns")
    assert all(f["targets"] == {} for f in pagehandlers.fields("toy", slots.links))


def test_the_catalog_route_declares_each_targets_answer(monkeypatch):
    real = catalog.not_offered

    def not_on_acp(row, available=None, harness=None, target=None):
        if row.name == "model" and target == "acp":
            return "model is not taken on acp", "leave model out"
        return real(row, available, harness, target)

    monkeypatch.setattr(catalog, "not_offered", not_on_acp)
    claude = catalog_answer()["claude"]
    assert claude["model"]["needs_absent"] is False
    assert claude["model"]["targets"] == {"acp": {"needs_absent": True, "shown": False,
                                                  "note": "model is not taken on acp"}}


def test_a_failed_catalog_read_says_only_the_class(monkeypatch):
    def broken(harness):
        raise RuntimeError("/home/someone/private/catalog.toml is unreadable")

    monkeypatch.setattr(catalog, "load", broken)
    status, said, raw = get("/api/catalog")
    assert status == 200 and said == {
        "state": "error", "detail": pagehandlers.UNEXPECTED.format("RuntimeError"),
        "harnesses": [], "harness_names": {}, "child_keys": None}
    assert b"someone" not in raw


# --- /api/presets -------------------------------------------------------------------------

#: Absolute paths a presets file names, as this system spells them: on Windows a path
#: from the root takes this process's drive (`/work` names none, so it isn't absolute).
A, B, WORK = (os.path.abspath(path) for path in ("/a", "/b", "/work"))
SRV_DEFAULT, SRV_THERE, SEAT_MD = (os.path.abspath(path)
                                   for path in ("/srv/default", "/srv/there", "/seat.md"))
ADD_DIRS = f"[{toml_string(A)}, {toml_string(B)}]"

PRESETS_FILE = f"""\
[seat.planner]
harness = "claude"
model = "opus"
brief = "the planner's brief, kept off the page"
add_dir = {ADD_DIRS}

[seat.broken]
harness = "claude"
effort = "loudest"

[project.moxi]
harness = "codex"
cwd = {toml_string(WORK)}
search = true
"""


def write_presets(text: str) -> None:
    where = presets.path()
    where.parent.mkdir(parents=True, exist_ok=True)
    where.write_text(text)


def test_presets_send_each_preset_spelled_with_its_brief_withheld():
    write_presets(PRESETS_FILE)
    status, said, raw = get("/api/presets")
    assert status == 200 and said["state"] == "up"
    named = {p["name"]: p for p in said["presets"]}
    assert [p["name"] for p in said["presets"]] == ["broken", "planner", "moxi"]
    planner = {v["name"]: v for v in named["planner"]["values"]}
    assert named["planner"]["kind"] == "seat" and named["planner"]["harness"] == "claude"
    assert planner["model"] == {"name": "model", "value": "opus", "items": None}
    assert planner["add_dir"] == {"name": "add_dir", "value": None, "items": [A, B]}
    assert planner["brief"] == {"name": "brief", "value": None, "items": None}
    assert b"kept off the page" not in raw
    moxi = {v["name"]: v["value"] for v in named["moxi"]["values"]}
    assert moxi == {"harness": "codex", "cwd": WORK, "search": "true"}
    assert [(p["where"], p["key"], p["level"]) for p in said["problems"]] == [
        ("seat.broken", "effort", "error")]


def test_a_presets_file_that_is_not_toml_is_one_problem():
    write_presets("[seat.planner\nharness = 'claude'\n")
    status, said, raw = get("/api/presets")
    assert status == 200 and said["state"] == "up" and said["presets"] == []
    [problem] = said["problems"]
    assert (problem["where"], problem["code"], problem["level"]) == ("file", "bad-file", "error")
    assert str(presets.path()).encode() not in raw


def test_no_presets_file_reads_empty():
    status, said, _ = get("/api/presets")
    assert status == 200 and said["state"] == "up" and said["presets"] == []
    assert said["default_children"] == [] and said["problems"] == []


# --- /api/form ----------------------------------------------------------------------------

FORM_FILE = f"""\
[defaults]
model = "sonnet"
cwd = {toml_string(SRV_DEFAULT)}
instructions = "the default instructions, kept off the page"

[seat.planner]
harness = "claude"
effort = "high"
scratch = true
add_dir = {ADD_DIRS}
brief = "the planner's brief, kept off the page"

[seat.filed]
instructions_file = {toml_string(SEAT_MD)}

[seat.coder]
harness = "codex"
approval = "never"
search = true

[project.there]
cwd = {toml_string(SRV_THERE)}
"""


def form(query: str = "") -> dict:
    status, said, raw = get("/api/form", query)
    assert status == 200 and said["state"] == "up" and said["detail"] is None, said
    assert b"kept off the page" not in raw
    return said


def form_rows(said: dict) -> dict[str, dict]:
    return {r["name"]: r for r in said["rows"]}


def test_the_form_gives_each_offered_row_in_catalog_order():
    write_presets(FORM_FILE)
    said = form("seat=planner")
    assert said["harness"] == "claude" and said["refused"] is None
    want = [row.name for row in (*catalog.launcher(), *catalog.load("claude"))
            if row.settable and row.offered(slots.links, "claude")]
    assert [r["name"] for r in said["rows"]] == want
    # A row this install doesn't offer has no entry: the form shows it off.
    assert "director" not in form_rows(said)


def test_the_form_spells_each_value_as_a_presets_value_with_its_source():
    write_presets(FORM_FILE)
    rows = form_rows(form("seat=planner"))
    assert rows["effort"] == {"name": "effort", "value": "high", "items": None,
                              "source": "preset", "withheld": False}
    assert rows["add_dir"] == {"name": "add_dir", "value": None, "items": [A, B],
                               "source": "preset", "withheld": False}
    assert rows["scratch"]["value"] == "true" and rows["scratch"]["source"] == "preset"
    assert rows["model"] == {"name": "model", "value": "sonnet", "items": None,
                             "source": "defaults", "withheld": False}
    # A row no layer sets holds its shipped default: a word for a word enum, else nothing.
    assert (rows["target"]["value"], rows["target"]["source"]) == ("terminal", "shipped")
    assert (rows["agent"]["value"], rows["agent"]["items"]) == (None, None)
    assert rows["harness"] == {"name": "harness", "value": "claude", "items": None,
                               "source": "preset", "withheld": False}


@pytest.mark.parametrize("harness", catalog.HARNESSES)
def test_the_form_lays_each_shipped_harness_as_a_launch_on_some_target_of_it(monkeypatch,
                                                                             harness):
    installed(monkeypatch, *EVERY_LINK)
    write_presets(FORM_FILE)
    laid = presets.layered(presets.Request(), harness=harness, available=slots.links,
                           some_target=True)
    want = [row.name for row in (*catalog.launcher(), *catalog.load(harness))
            if row.settable and row.name in laid.values]
    assert [r["name"] for r in form(f"harness={harness}")["rows"]] == want
    # A launch on the layers' target lays the same rows, but the comms rows of a harness
    # whose acp mode alone links comms: Grok's and Muse's terminal mode links it too.
    on_target = presets.layered(presets.Request(), harness=harness, available=slots.links)
    assert set(laid.values) - set(on_target.values) == (
        {"comms_tools", "director", "headless_exit", "steered_by", "takes_policy_directors"}
        if harness == "antigravity" else set())


def test_the_form_lays_a_row_only_another_target_takes(monkeypatch):
    toy_acp(monkeypatch)
    write_presets(f'[seat.s]\nharness = "toy"\n{POLICY} = false\n')
    rows = form_rows(form("seat=s"))
    assert rows[POLICY] == {"name": POLICY, "value": "false", "items": None,
                            "source": "preset", "withheld": False}
    assert (rows["target"]["value"], rows["target"]["source"]) == ("terminal", "shipped")
    # With no preset the row holds its shipped default.
    assert form_rows(pagehandlers.form(harness="toy"))[POLICY]["source"] == "shipped"
    # A preset whose own target doesn't take the row is refused, as its launch is.
    write_presets(f'[seat.s]\nharness = "toy"\ntarget = "slot"\n{POLICY} = false\n')
    said = form("seat=s")
    assert said["rows"] == [] and said["refused"]["problem"] == (
        f"seat.s: {POLICY} is not taken by toy launches"), said


def test_the_form_shows_one_place_whole_from_the_latest_layer():
    write_presets(FORM_FILE)
    rows = form_rows(form("seat=planner"))
    assert [(rows[n]["value"], rows[n]["source"]) for n in ("cwd", "project", "scratch")] == [
        (None, "shipped"), (None, "shipped"), ("true", "preset")]
    rows = form_rows(form("project_preset=there"))
    assert (rows["cwd"]["value"], rows["cwd"]["source"]) == (SRV_THERE, "preset")
    rows = form_rows(form())
    assert (rows["cwd"]["value"], rows["cwd"]["source"]) == (SRV_DEFAULT, "defaults")
    assert (rows["scratch"]["value"], rows["scratch"]["source"]) == ("false", "shipped")


def test_a_text_written_inline_comes_withheld_from_either_layer():
    write_presets(FORM_FILE)
    rows = form_rows(form("seat=planner"))
    assert rows["brief"] == {"name": "brief", "value": None, "items": None,
                             "source": "preset", "withheld": True}
    assert rows["instructions"] == {"name": "instructions", "value": None, "items": None,
                                    "source": "defaults", "withheld": True}
    # A spelling another layer's replaced is at its default, and nothing is withheld.
    rows = form_rows(form("seat=filed"))
    assert rows["instructions"] == {"name": "instructions", "value": None, "items": None,
                                    "source": "shipped", "withheld": False}
    assert (rows["instructions_file"]["value"], rows["instructions_file"]["withheld"]) == (
        SEAT_MD, False)


def test_the_form_is_drawn_for_the_presets_harness_or_the_one_asked():
    write_presets(FORM_FILE)
    said = form("seat=coder")
    assert said["harness"] == "codex"
    rows = form_rows(said)
    assert rows["approval"]["value"] == "never" and rows["search"]["value"] == "true"
    assert "permission_mode" not in rows
    said = form("project_preset=there&harness=codex")
    assert said["harness"] == "codex" and "sandbox" in form_rows(said)
    # The harness row holds the layers' harness; the form is drawn for the one asked.
    assert form_rows(said)["harness"]["value"] == "claude"


def test_both_presets_named_are_refused_in_the_resolvers_words():
    write_presets(FORM_FILE)
    said = form("seat=planner&project_preset=there")
    assert said["rows"] == [] and said["harness"] == "claude"
    assert said["refused"] == {"code": "bad-value", "row": None,
                               "problem": "a launch names at most one preset",
                               "hint": "give --seat or --project-preset, not both"}


def test_a_harness_the_preset_cant_be_laid_for_answers_refused():
    write_presets(FORM_FILE)
    said = form("seat=coder&harness=claude")
    assert said["harness"] == "claude" and said["rows"] == []
    assert said["refused"]["code"] == "bad-preset" and said["refused"]["row"] == "approval"


def test_an_unknown_preset_or_an_unreadable_file_answers_refused():
    write_presets(FORM_FILE)
    said = form("seat=nobody")
    assert said["refused"]["code"] == "no-preset" and said["rows"] == []
    write_presets("[seat.planner\n")
    said = form("seat=planner")
    assert said["refused"]["code"] == "bad-config" and said["harness"] == "claude"
    status, _, _ = get("/api/form", "harness=gemini")
    assert status in (400, 422)


def test_no_presets_file_gives_the_shipped_defaults():
    said = form()
    assert said["harness"] == "claude" and said["refused"] is None
    assert {r["source"] for r in said["rows"]} == {"shipped"}


def form_modes(query: str = "") -> dict[str, str | None]:
    """The form's mode in each target, in the harness row's sorted target order."""
    said = form(query)
    assert [m["target"] for m in said["modes"]] == ["acp", "headless", "slot", "terminal"]
    return {m["target"]: m["mode"] for m in said["modes"] if m["target"] != "acp"}


def test_the_form_names_the_command_a_launch_composes_in_each_target():
    assert form()["modes"] == [{"target": "acp", "mode": None, "fixed": []},
                               {"target": "headless", "mode": "print", "fixed": []},
                               {"target": "slot", "mode": "interactive", "fixed": []},
                               {"target": "terminal", "mode": "interactive", "fixed": []}]
    assert form_modes("harness=codex") == {"terminal": "interactive", "headless": "exec",
                                           "slot": "interactive"}


def test_the_forms_modes_follow_turns_host_for_codex(monkeypatch):
    """Beside a turns that gives no reason the host is offered for each target, whether or
    not Python has Unix sockets; beside an older turns where it has none, a headless
    launch is exec."""
    installed(monkeypatch, "turns")
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "unix_sockets", lambda: False)
    assert form_modes("harness=codex") == {"terminal": "host", "headless": "host",
                                           "slot": "host"}
    assert form_modes("harness=claude")["terminal"] == "interactive"
    monkeypatch.setattr(presets, "headless_without_sockets", lambda: True)
    assert form_modes("harness=codex") == {"terminal": "host", "headless": "exec",
                                           "slot": "host"}


def test_the_forms_modes_are_null_where_a_launch_under_the_identity_is_refused(monkeypatch):
    installed(monkeypatch, "comms", "turns")
    monkeypatch.setattr(presets, "_host_installed", lambda: True)
    monkeypatch.setattr(presets, "comms_codex", lambda: True)
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace(
        HEADLESS=frozenset({"claude", "codex"})))
    assert form_modes("identity=planner") == {"terminal": "interactive", "headless": "print",
                                              "slot": "interactive"}
    monkeypatch.setattr(presets, "comms_api", lambda: SimpleNamespace())
    assert form_modes("harness=codex&identity=planner") == {
        "terminal": "host", "headless": None, "slot": "host"}
    # Where comms' wrapper takes the headless flags, a Codex launch under a name runs
    # headless in the host too; Claude's stays refused while comms doesn't name it.
    monkeypatch.setattr(presets, "comms_api",
                        lambda: SimpleNamespace(HEADLESS=frozenset({"codex"})))
    assert form_modes("harness=codex&identity=planner") == {
        "terminal": "host", "headless": "host", "slot": "host"}
    assert form_modes("identity=planner")["headless"] is None
    # Without its wrapper's host a Codex launch under a name is refused everywhere.
    monkeypatch.setattr(presets, "_host_installed", lambda: False)
    assert form_modes("harness=codex&identity=planner") == {
        "terminal": None, "headless": None, "slot": None}
    assert form_modes("harness=codex")["terminal"] == "interactive"


def test_an_identity_changes_no_mode_without_comms():
    assert form_modes("identity=planner") == form_modes()
    assert form_modes("harness=codex&identity=planner") == form_modes("harness=codex")


def test_the_forms_modes_are_for_the_harness_it_is_drawn_for():
    write_presets(FORM_FILE)
    assert form_modes("seat=coder")["headless"] == "exec"
    # A form that is refused still says its harness's modes.
    said = form("seat=coder&harness=claude")
    assert said["rows"] == [] and said["modes"][1] == {"target": "headless", "mode": "print",
                                                       "fixed": []}
    # Every mode named is one some row of that harness composes into. None where no mode
    # composes the target: Antigravity refuses headless.
    for harness in catalog.HARNESSES:
        known = {mode for row in catalog.load(harness) for mode in row.modes}
        assert set(form_modes(f"harness={harness}").values()) - {None} <= known
    assert form_modes("harness=muse") == {
        "terminal": "interactive", "headless": "exec", "slot": "interactive"}
    assert form_modes("harness=antigravity") == {
        "terminal": "interactive", "headless": None, "slot": "interactive"}
    assert form_modes("harness=opencode") == {
        "terminal": "interactive", "headless": "run", "slot": "interactive"}
    assert form_modes("harness=pi") == {
        "terminal": "interactive", "headless": "print", "slot": "interactive"}


def test_the_forms_modes_carry_target_fixed_values():
    by_target = {entry["target"]: entry["fixed"] for entry in form("harness=muse")["modes"]}
    assert by_target == {
        "terminal": [],
        "headless": [],
        "slot": [{"name": "trust_cwd", "value": "true", "items": None}],
        "acp": [],
    }
    for harness in ("claude", "codex", "grok"):
        assert all(entry["fixed"] == [] for entry in form(f"harness={harness}")["modes"])


def accounts_listed(tmp_path) -> None:
    import moxi.config

    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default"},
        {"id": "backup", "harness": "claude", "name": "Backup",
         "home": str(tmp_path / "backup"), "default": True},
    ], by="test")


def account_entries(said: dict) -> list[tuple]:
    return [(a["id"], a["name"], a["marks"], a["chosen"], a["folder"])
            for a in said["accounts"]]


def test_the_form_offers_no_account_while_the_harness_has_one():
    write_presets(FORM_FILE)
    assert form("seat=planner")["accounts"] == []
    assert form("harness=codex")["accounts"] == []


def test_the_form_offers_each_listed_account_with_the_default_chosen(tmp_path):
    accounts_listed(tmp_path)
    write_presets(FORM_FILE)
    assert account_entries(form("seat=planner")) == [
        ("main", "Main", [], False, None),
        ("backup", "Backup", ["default"], True, None)]
    # Another harness has its own accounts: one, so none to pick.
    assert form("harness=codex")["accounts"] == []


def test_the_form_chooses_the_account_a_preset_pins(tmp_path):
    accounts_listed(tmp_path)
    write_presets(f"""{FORM_FILE}
[seat.pinned]
harness = "claude"
account = "main"

[seat.folder]
harness = "claude"
profile_dir = {toml_string(str(tmp_path / "backup"))}

[seat.elsewhere]
harness = "claude"
profile_dir = {toml_string(str(tmp_path / "other"))}
""")
    assert account_entries(form("seat=pinned")) == [
        ("main", "Main", ["from preset"], True, None),
        ("backup", "Backup", ["default"], False, None)]
    # A folder pin chooses the account whose home it is.
    assert account_entries(form("seat=folder")) == [
        ("main", "Main", [], False, None),
        ("backup", "Backup", ["default", "from preset"], True, None)]
    # A folder no account holds is what the launch gets: offered first, unlisted.
    said = form("seat=elsewhere")
    assert account_entries(said)[0] == (
        "", "", ["unlisted, from preset"], True, str(tmp_path / "other"))
    assert [a["chosen"] for a in said["accounts"][1:]] == [False, False]


def test_an_unreadable_accounts_list_costs_the_form_only_its_picker(tmp_path):
    import moxi.config

    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default"},
        {"id": "main", "harness": "claude", "name": "Again", "home": str(tmp_path / "again")},
    ], by="test")
    write_presets(FORM_FILE)
    said = form("seat=planner")
    assert said["state"] == "up" and said["refused"] is None
    assert said["rows"] and said["accounts"] == []


def test_a_failed_form_read_says_only_the_class(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("/home/someone/private/presets.toml")

    monkeypatch.setattr(presets, "layered", broken)
    status, said, raw = get("/api/form", "seat=planner")
    assert status == 200 and said["state"] == "error" and said["rows"] == []
    assert said["detail"] == pagehandlers.UNEXPECTED.format("RuntimeError")
    assert b"someone" not in raw


# --- /api/launches ------------------------------------------------------------------------

def seed(conn, request_id: str, at: str, **more) -> None:
    store.insert(conn, request_id=request_id, by="ann", harness="claude", target="slot",
                 cwd="/work", values={"model": "opus"}, argv=["claude", "the brief text"],
                 env={"MOXI_LAUNCHER_REQUEST": "secret-stamp"}, posture="operator",
                 session_id=SID if request_id == "r1" else str(uuid.uuid4()), slot="3",
                 brief="the brief text", base_env={"HOME": "/users/ann-secret"}, at=at,
                 **more)


@pytest.fixture
def conn():
    conn = store.connect()
    seed(conn, "r1", "2026-01-01T00:00:00.000000Z")
    seed(conn, "r2", "2026-01-02T00:00:00.000000Z", preset_kind="seat",
         preset_name="planner")
    seed(conn, "r3", "2026-01-03T00:00:00.000000Z")
    yield conn
    conn.close()


def test_ended_answers_with_the_count_and_newest_ends(conn):
    at = "2026-01-02T06:00:00.000000Z"
    store.add_event(conn, "ended", request_id="r1", at=at)
    store.set_title(conn, "r1", "Past midnight")
    store.add_event(conn, "gone", request_id="r2", at="2026-01-02T05:59:59.999999Z")
    status, said, _ = get("/api/ended", "since=2026-01-02T00:00:00-06:00")
    assert status == 200
    assert said == {"count": 1, "items": [
        {"at": at, "harness": "claude", "name": "Past midnight",
         "request_id": "r1", "session_id": SID},
    ]}


def test_ended_refuses_a_bad_since():
    status, said, _ = get("/api/ended", "since=midnight")
    assert status == 422
    assert "since must be an ISO time" in said["refused"]


def test_ended_with_no_log_reads_zero():
    status, said, _ = get("/api/ended", "since=2026-01-01T00:00:00Z")
    assert status == 200
    assert said == {"count": 0, "items": []}


def test_launches_come_newest_first_cut_to_what_the_page_shows(conn):
    status, said, raw = get("/api/launches")
    assert status == 200 and said["state"] == "up" and said["refused"] is None
    assert [row["request_id"] for row in said["launches"]] == ["r3", "r2", "r1"]
    first = said["launches"][1]
    assert set(first) == set(page.LAUNCH.items)
    assert (first["preset_kind"], first["preset_name"], first["cwd"]) == ("seat", "planner",
                                                                          "/work")
    assert first["state"] == "spawning" and first["stale"] is True
    for secret in (b"the brief text", b"secret-stamp", b"ann-secret"):
        assert secret not in raw


def test_a_launch_carries_its_name_model_and_effort_as_the_running_launches_do(conn):
    store.insert(conn, request_id="r4", by="ann", harness="codex", target="headless",
                 cwd="/work/kestrel", values={"model": "gpt-5", "effort": "high",
                                              "name": "kestrel-helper"},
                 argv=["codex"], env={}, posture="operator", identity="kestrel-lead",
                 at="2026-01-04T00:00:00.000000Z")
    store.insert(conn, request_id="r5", by="ann", harness="claude", target="slot",
                 cwd="/work/kestrel", values={"effort": ""}, argv=["claude"], env={},
                 posture="operator", identity="kestrel-lead", session_id=str(uuid.uuid4()),
                 at="2026-01-05T00:00:00.000000Z")
    _, said, _ = get("/api/launches")
    rows = {row["request_id"]: row for row in said["launches"]}
    assert (rows["r4"]["name"], rows["r4"]["model"], rows["r4"]["effort"]) == (
        "kestrel-helper", "gpt-5", "high")
    # With no name, the comms name; an empty value sets nothing.
    assert (rows["r5"]["name"], rows["r5"]["model"], rows["r5"]["effort"]) == (
        "kestrel-lead", None, None)
    assert rows["r1"]["model"] == "opus"
    # With neither, the folder's name and the time it started on this machine's clock,
    # as every list of launches names it.
    assert rows["r1"]["name"] == names.shown(store.get(conn, "r1"))
    assert rows["r1"]["name"].startswith("work ")
    # One launch asked by its id carries the same.
    _, said, _ = get("/api/launches", "request=r4")
    assert said["launches"][0]["name"] == "kestrel-helper"
    # Each row names its harness as a person knows it.
    assert (rows["r4"]["harness_name"], rows["r5"]["harness_name"]) == ("Codex", "Claude Code")
    assert said["launches"][0]["harness_name"] == "Codex"
    assert not hasattr(pagehandlers, "_recorded")


def test_each_launch_carries_its_run_as_the_launch_log_reads_it(conn):
    """A live agent launch and a live command launch read `running`; an ended one,
    `ended`; one whose process is gone with no end written, `gone`; and a row whose run
    can't be read, null."""
    me = proc.identity(os.getpid())
    store.set_state(conn, "r1", "started", pid=me.pid, pid_started=me.started)
    store.set_state(conn, "r2", "started", pid=me.pid, pid_started=1.0)
    store.set_state(conn, "r3", "started", pid=me.pid, pid_started=1.0)
    store.add_event(conn, "ended", {"status": 0}, request_id="r3")
    store.insert(conn, request_id="c1", by="ann", harness="command", target="headless",
                 cwd="/work", values={}, argv=["make", "check"], env={}, posture="operator",
                 at="2026-01-04T00:00:00.000000Z")
    store.set_state(conn, "c1", "started", pid=me.pid, pid_started=me.started)
    _, said, _ = get("/api/launches")
    runs = {row["request_id"]: row["run"] for row in said["launches"]}
    assert runs == {"r1": "running", "r2": "gone", "r3": "ended", "c1": "running"}
    # As `moxi launcher log` reads it.
    assert runs == {row.request_id: listing.run_state(conn, row)[0]
                    for row in store.log(conn)}
    # One launch asked by its id carries it too.
    assert get("/api/launches", "request=c1")[1]["launches"][0]["run"] == "running"


def test_a_launch_whose_run_cant_be_read_carries_null_and_the_others_stand(conn, monkeypatch):
    real = listing.run_state

    def broken(conn_, row):
        if row.request_id == "r2":
            raise RuntimeError("/home/someone/private")
        return real(conn_, row)

    monkeypatch.setattr(listing, "run_state", broken)
    status, said, raw = get("/api/launches")
    assert status == 200 and said["state"] == "up"
    runs = {row["request_id"]: row["run"] for row in said["launches"]}
    assert runs["r2"] is None and runs["r1"] is not None and runs["r3"] is not None
    assert b"someone" not in raw


def test_each_queue_job_names_its_harness_as_a_person_knows_it(conn, monkeypatch):
    from moxi import harnesses

    from moxi_launcher import queue_store

    monkeypatch.setattr(harnesses, "display_name",
                        lambda name, env=None: {"codex": "My Codex"}.get(name, name))
    common = {"by": "ann", "notify": None, "cwd": "/work", "brief": ""}
    queue_store.add(conn, job_id="agent", work="fix", harness="codex", chain="agent",
                    settings={}, **common)
    queue_store.add(conn, job_id="either", work="fix", harness="any", chain="either",
                    settings={}, **common)
    queue_store.add(conn, job_id="cmd", work="command", harness="command", chain="cmd",
                    settings={"command": True, "argv": ["make", "check"], "cwd": "/work"},
                    **common)
    status, said, _ = get("/api/queue")
    assert status == 200 and said["state"] == "up"
    jobs = {job["job_id"]: job for job in said["jobs"]}
    assert set(jobs["agent"]) == set(page.QUEUE_JOB.items)
    assert {name: (job["harness"], job["harness_name"]) for name, job in jobs.items()} == {
        "agent": ("codex", "My Codex"), "either": ("any", "any"), "cmd": ("command", "command")}


def test_launches_page_on_by_limit_and_before(conn):
    _, said, _ = get("/api/launches", "limit=1")
    assert [row["request_id"] for row in said["launches"]] == ["r3"]
    before = said["launches"][0]["created_at"]
    _, said, _ = get("/api/launches", f"limit=5&before={before}")
    assert [row["request_id"] for row in said["launches"]] == ["r2", "r1"]


def test_a_request_id_answers_its_row_its_refusal_or_nothing_yet(conn):
    _, said, _ = get("/api/launches", "request=r2")
    assert [row["request_id"] for row in said["launches"]] == ["r2"]
    assert said["refused"] is None
    _, said, _ = get("/api/launches", "request=r9")
    assert (said["launches"], said["refused"]) == ([], None)
    store.add_event(conn, store.LAUNCH_REFUSED,
                    {"code": "occupied", "row": "slot", "problem": "slot 3 is taken",
                     "hint": "pick another slot"}, request_id="r9")
    _, said, _ = get("/api/launches", "request=r9")
    assert said["launches"] == []
    assert said["refused"] == {"code": "occupied", "row": "slot",
                               "problem": "slot 3 is taken", "hint": "pick another slot"}


def test_a_failed_launch_asked_by_its_id_carries_the_sentence_recorded_for_it(conn):
    _, said, _ = get("/api/launches", "request=r2")
    assert said["why"] is None
    store.set_state(conn, "r2", "failed", reason="occupied")
    _, said, _ = get("/api/launches", "request=r2")
    assert (said["launches"][0]["reason"], said["why"]) == ("occupied", None)
    store.add_event(conn, "start-failed", {"reason": "occupied", "why": "an older try"},
                    request_id="r2")
    store.add_event(conn, "start-failed",
                    {"reason": "occupied", "why": "slots refused the slot: slot 3 is taken"},
                    request_id="r2")
    _, said, _ = get("/api/launches", "request=r2")
    assert said["why"] == "slots refused the slot: slot 3 is taken"
    # The log's page names no one launch, and carries no sentence.
    assert get("/api/launches")[1]["why"] is None


def test_a_launch_asked_by_its_id_says_when_slots_made_a_slot_for_it(conn):
    _, said, _ = get("/api/launches", "request=r2")
    assert said["slot_made"] is False
    store.add_event(conn, targets.SLOT_MADE, {"slot": 4}, request_id="r2")
    _, said, _ = get("/api/launches", "request=r2")
    assert said["slot_made"] is True
    assert get("/api/launches")[1]["slot_made"] is False


@pytest.mark.parametrize("query,words", [
    ("request=r1&limit=2", "request is asked alone, without limit"),
    ("before=yesterday", "before is a time"),
    ("limit=0", "limit is 1 or more"),
])
def test_a_query_the_launch_log_cant_take_is_refused(conn, query, words):
    status, said, _ = get("/api/launches", query)
    assert status == 422 and said["refused"].startswith(words)


def test_no_launch_log_reads_empty_and_makes_none():
    status, said, _ = get("/api/launches")
    assert (status, said) == (200, {"state": "up", "detail": None, "launches": [],
                                    "refused": None, "why": None,
                                    "slot_made": False})
    assert not store.path().exists()


def test_a_failed_launch_log_read_says_only_the_class(conn, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("/home/someone/private/launcher.db is locked")

    monkeypatch.setattr(store, "log", broken)
    status, said, raw = get("/api/launches")
    assert status == 200 and said["state"] == "error"
    assert said["detail"] == pagehandlers.UNEXPECTED.format("RuntimeError")
    assert b"someone" not in raw


# --- /api/runs ----------------------------------------------------------------------------

def me() -> str:
    ident = proc.identity(os.getpid())
    return f"proc:{ident.pid}@{ident.started:.6f}"


def ran(conn, request_id: str = "r1", outcome: str = "nudged"):
    run = store.insert_run(conn, kind="keep-warm", mode="ask", request_id=request_id,
                           session_id=SID, by="launcher", state="acting", job=me(),
                           handoff_path="/notes/handoff.md")
    store.add_run_event(conn, run.run_id, "note",
                        {"verdict": "taken", "why": "", "text": "the whole notice"})
    store.add_run_event(conn, run.run_id, "wait", {"word": "person", "detail": "typing"})
    store.add_run_event(conn, run.run_id, "pane-ended", {"pane_id": "%7", "status": 0})
    store.add_run_event(conn, run.run_id, "answer", {"outcome": "at-dialog", "why": "w",
                                                     "capture": "/state/screens/r1.txt"})
    store.end_run(conn, run.run_id, outcome)
    return run.run_id


def test_runs_come_with_their_events_detail_as_text(conn):
    run_id = ran(conn)
    status, said, raw = get("/api/runs")
    assert status == 200 and said["state"] == "up"
    [run] = said["runs"]
    assert set(run) == set(page.RUN.items)
    assert (run["run_id"], run["outcome"], run["handoff_path"]) == (run_id, "nudged",
                                                                   "/notes/handoff.md")
    assert [(e["kind"], json.loads(e["detail"])) for e in run["events"]] == [
        ("note", {"verdict": "taken", "why": ""}),
        ("wait", {"word": "person", "detail": "typing"}),
        ("pane-ended", {"status": 0}),
        ("answer", {"outcome": "at-dialog", "why": "w"})]
    assert b"the whole notice" not in raw and b"proc:" not in raw
    assert b"%7" not in raw and b"screens" not in raw


def test_runs_by_run_by_launch_and_paged(conn):
    first = ran(conn, "r1")
    second = ran(conn, "r2")
    _, said, _ = get("/api/runs", f"run={first}")
    assert [r["run_id"] for r in said["runs"]] == [first]
    _, said, _ = get("/api/runs", "run=nope")
    assert said["runs"] == []
    _, said, _ = get("/api/runs", "request=r2")
    assert [r["run_id"] for r in said["runs"]] == [second]
    _, said, _ = get("/api/runs", "limit=1")
    assert [r["run_id"] for r in said["runs"]] == [second]
    status, said, _ = get("/api/runs", f"run={first}&request=r1")
    assert status == 422 and said["refused"] == "run is asked alone, without request"


def test_no_launch_log_has_no_runs():
    assert get("/api/runs")[1] == {"state": "up", "detail": None, "runs": []}


# --- /api/places --------------------------------------------------------------------------

def launched(connection, request_id: str, at: str, **more) -> None:
    """A launch the page server's own actor made, started in a terminal."""
    args = {"request_id": request_id, "by": first.actor(), "harness": "codex",
            "target": "terminal", "cwd": "/work", "values": {}, "argv": ["codex"],
            "env": {}, "posture": "operator", "at": at}
    store.insert(connection, **{**args, **more})


@pytest.fixture
def log():
    conn = store.connect()
    yield conn
    conn.close()


def test_places_are_the_actors_own_newest_first_with_the_actor_named(log):
    launched(log, "a", "2026-01-01T09:00:00.000000Z", cwd="/work/one")
    launched(log, "b", "2026-01-01T10:00:00.000000Z", cwd="/src/proj-a/docs",
             project_key="proj-a")
    launched(log, "c", "2026-01-01T11:00:00.000000Z", cwd="/work/one")
    launched(log, "d", "2026-01-01T12:00:00.000000Z", cwd="/work/theirs", by="alice")
    status, said, _ = get("/api/places")
    assert (status, said) == (200, {
        "state": "up", "detail": None, "projects": False, "actor": first.actor(),
        "home": os.path.expanduser("~"),
        "places": [
            {"project_key": None, "cwd": "/work/one", "at": "2026-01-01T11:00:00.000000Z"},
            {"project_key": "proj-a", "cwd": "/src/proj-a/docs",
             "at": "2026-01-01T10:00:00.000000Z"}],
        "unread": None})
    assert said["actor"] != "alice"


def test_places_leave_out_failed_relaunched_resumed_and_scratch_launches(log):
    launched(log, "kept", "2026-01-01T09:00:00.000000Z", cwd="/work/kept")
    launched(log, "failed", "2026-01-01T10:00:00.000000Z", cwd="/work/failed")
    store.set_state(log, "failed", "failed", reason="exited")
    launched(log, "again", "2026-01-01T11:00:00.000000Z", cwd="/work/again",
             relaunch_of="kept")
    launched(log, "resumed", "2026-01-01T12:00:00.000000Z", cwd="/work/resumed",
             resume_of="kept", session_id="thread-1")
    launched(log, "scratch", "2026-01-01T13:00:00.000000Z", cwd="/tmp/scratch-1",
             values={"scratch": True})
    assert [p["cwd"] for p in get("/api/places")[1]["places"]] == ["/work/kept"]


def test_places_stop_at_five(log):
    for number in range(7):
        launched(log, f"r{number}", f"2026-01-01T1{number}:00:00.000000Z",
                 cwd=f"/work/{number}")
    assert [p["cwd"] for p in get("/api/places")[1]["places"]] == [
        f"/work/{number}" for number in (6, 5, 4, 3, 2)]


# --- again on the launch log -----------------------------------------------------------

SOURCED = {"sources": {"harness": "request"}}


def every_kind(conn) -> dict[str, str]:
    """One launch the reader can run again, and one of each kind that can't: a failed, a
    relaunched, a resumed, a forked and a scratch launch, another user's, and one with no
    sources recorded. Returns each kind's request id."""
    kinds = {
        "good": {},
        "failed": {},
        "relaunch": {"relaunch_of": "r-good"},
        "resume": {"resume_of": "r-good"},
        "fork": {"fork_of": "s-good"},
        "scratch": {"values": {**SOURCED, "scratch": True}},
        "other-user": {"by": f"not-{first.actor()}"},
        "no-sources": {"values": {}},
    }
    for number, (kind, more) in enumerate(kinds.items()):
        launched(conn, f"r-{kind}", f"2026-01-01T1{number}:00:00.000000Z",
                 **{"values": SOURCED, **more})
    store.set_state(conn, "r-failed", "failed", reason="exited")
    return {kind: f"r-{kind}" for kind in kinds}


def test_each_launch_says_whether_the_reader_may_run_it_again_by_made_again(log):
    ids = every_kind(log)
    _, said, _ = get("/api/launches")
    again = {row["request_id"]: row["again"] for row in said["launches"]}
    assert again == {request_id: kind == "good" for kind, request_id in ids.items()}
    # The one rule, and no second copy of it.
    me = first.actor()
    assert again == {row.request_id: pagehandlers.made_again(row, me)
                     for row in store.log(log)}
    assert all(type(value) is bool for value in again.values())


def test_again_is_in_every_page_and_in_the_read_by_id(log):
    ids = every_kind(log)
    _, said, _ = get("/api/launches", "limit=3")
    assert [row["again"] for row in said["launches"]] == [False, False, False]
    before = said["launches"][-1]["created_at"]
    _, said, _ = get("/api/launches", f"limit=50&before={before}")
    assert {row["request_id"]: row["again"] for row in said["launches"]} == {
        ids["good"]: True, ids["failed"]: False, ids["relaunch"]: False,
        ids["resume"]: False, ids["fork"]: False}
    for kind, request_id in ids.items():
        _, said, _ = get("/api/launches", f"request={request_id}")
        assert said["launches"][0]["again"] is (kind == "good"), kind


def test_the_launches_topic_carries_again_as_the_route_does(log):
    ids = every_kind(log)
    found = pagehandlers.gather_launches()
    assert found["state"] == "up"
    assert {row["request_id"]: row["again"] for row in found["launches"]} == {
        request_id: kind == "good" for kind, request_id in ids.items()}
    # The page server cuts each topic's rows to what it declares.
    assert "again" in declared_by_route()["/api/events topic launches"]


def test_again_costs_no_query_of_its_own_with_3_launches_or_300(log, monkeypatch):
    # The run is read for each row on its own; the rest is the one read of the page.
    monkeypatch.setattr(listing, "run_state", lambda conn, row: ("ended", None))
    seen: list[str] = []
    real = store.connect

    def traced(*args, **kwargs):
        conn = real(*args, **kwargs)
        conn.set_trace_callback(seen.append)
        return conn

    monkeypatch.setattr(store, "connect", traced)

    def selects(count: int) -> int:
        for number in range(count):
            launched(log, f"r{number}", f"2026-01-01T10:00:00.{number:06d}Z", values=SOURCED)
        log.commit()
        seen.clear()
        found = pagehandlers.launches(limit=300)
        assert len(found["launches"]) == count
        assert all(row["again"] for row in found["launches"])
        return len([text for text in seen if text.lstrip().upper().startswith("SELECT")])

    few = selects(3)
    log.execute("DELETE FROM launches")
    log.commit()
    assert selects(300) == few


def test_places_say_whether_a_launch_may_name_a_project(monkeypatch):
    assert get("/api/places")[1]["projects"] is False
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda name: name == "projects")
    assert get("/api/places")[1]["projects"] is True


def test_a_launch_made_under_a_comms_name_is_that_names_place(log, monkeypatch):
    launched(log, "mine", "2026-01-01T09:00:00.000000Z", cwd="/work/mine")
    launched(log, "theirs", "2026-01-01T10:00:00.000000Z", cwd="/work/theirs",
             by="planner")
    monkeypatch.setenv(first.comms_name_env(), "planner")
    said = get("/api/places")[1]
    assert said["actor"] == "planner"
    assert [p["cwd"] for p in said["places"]] == ["/work/theirs"]


def test_no_launch_log_reads_no_place_and_makes_none():
    status, said, _ = get("/api/places")
    assert (status, said) == (200, {"state": "up", "detail": None, "projects": False,
                                    "actor": first.actor(),
                                    "home": os.path.expanduser("~"), "places": [],
                                    "unread": None})
    assert not store.path().exists()


def test_a_failed_places_read_says_only_the_class(log, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("/home/someone/private/launcher.db")

    monkeypatch.setattr(store, "places", broken)
    status, said, raw = get("/api/places")
    assert status == 200 and said == {
        "state": "error", "detail": pagehandlers.UNEXPECTED.format("RuntimeError"),
        "projects": False, "actor": first.actor(), "home": os.path.expanduser("~"),
        "places": []}
    assert b"someone" not in raw


def test_places_name_the_home_dir_the_page_server_sees(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "elsewhere"))  # the home on Windows
    assert get("/api/places")[1]["home"] == str(tmp_path / "elsewhere")


class StoreBroken(Exception):
    """projects' refusal of an unreadable store, with its reason."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def project_row(key: str, kind: str, root: str) -> SimpleNamespace:
    return SimpleNamespace(key=key, kind=kind, root=root)


@pytest.fixture
def modules_there(monkeypatch):
    """projects and notes installed, each answering what `there` holds: projects' rows, or
    an exception its read raises; notes' one-offs, or None for a notes that does not load."""
    there = {"projects": [], "notes": [], "installed": {"projects", "notes"}}

    def list_projects(kind=None):
        if isinstance(there["projects"], BaseException):
            raise there["projects"]
        return [row for row in there["projects"] if kind is None or row.kind == kind]

    def inbox_list():
        return there["notes"]

    real = modules.load

    def load(name, interface=None):
        if name not in ("projects", "notes"):
            return real(name, interface=interface)
        if name == "projects":
            return SimpleNamespace(ok=True, state=modules.PRESENT, reason="",
                                   api=SimpleNamespace(list_projects=list_projects))
        if name == "notes" and there["notes"] is not None:
            return SimpleNamespace(ok=True, state=modules.PRESENT, reason="",
                                   api=SimpleNamespace(inbox_list=inbox_list))
        return SimpleNamespace(ok=False, state="broken", reason="its import failed", api=None)

    monkeypatch.setattr(pagehandlers, "_available",
                        lambda: lambda name: name in there["installed"])
    monkeypatch.setattr(slots, "links", lambda name: name in there["installed"])
    monkeypatch.setattr(modules, "load", load)
    return there


def test_places_list_every_projects_row_with_its_kind_and_root(modules_there):
    modules_there["projects"] = [project_row("atlas", "project", "/src/atlas"),
                                 project_row("career", "agent", "/home/you/agents/career"),
                                 project_row("gardening", "topic", "/notes/topics/gardening")]
    said = get("/api/places")[1]
    assert said["listed"] == [
        {"key": "atlas", "kind": "project", "root": "/src/atlas"},
        {"key": "career", "kind": "agent", "root": "/home/you/agents/career"},
        {"key": "gardening", "kind": "topic", "root": "/notes/topics/gardening"}]
    assert said["unread"] is None


@pytest.fixture
def notes_inbox():
    """notes' own `Inbox`, loaded before `modules_there` stands in for notes; the test
    skips without notes."""
    found = modules.load("notes", interface=1)
    if found.state != modules.PRESENT:
        pytest.skip(f"notes is not installed: {found.reason}")
    return found.api.Inbox


def test_places_list_notes_inbox_one_offs(notes_inbox, modules_there):
    inbox = Path(os.path.abspath("/notes/inbox/2026-11-26-tax-forms"))
    modules_there["notes"] = [notes_inbox("2026-11-26-tax-forms", inbox,
                                          "2026-11-26T10:00:00Z")]
    said = get("/api/places")[1]
    assert said["inbox"] == [{"slug": "2026-11-26-tax-forms",
                              "path": str(inbox),
                              "modified": "2026-11-26T10:00:00Z"}]


def test_without_projects_or_notes_places_carry_neither_list(modules_there):
    modules_there["installed"] = set()
    said = get("/api/places")[1]
    assert "listed" not in said and "inbox" not in said and said["unread"] is None


def test_with_projects_and_no_notes_places_list_rows_and_no_inbox(modules_there):
    modules_there["installed"] = {"projects"}
    said = get("/api/places")[1]
    assert said["listed"] == [] and "inbox" not in said


def test_projects_that_cant_be_read_list_nothing_and_say_why(modules_there):
    modules_there["projects"] = StoreBroken("the projects store is locked")
    said = get("/api/places")[1]
    assert said["state"] == "up"
    assert said["listed"] == []
    assert said["unread"] == "projects can't be read: the projects store is locked"


def test_notes_that_does_not_load_lists_no_inbox_and_says_why(modules_there):
    modules_there["notes"] = None
    said = get("/api/places")[1]
    assert said["inbox"] == []
    assert said["unread"] == "notes can't be read: its import failed"


# --- /api/targets -------------------------------------------------------------------------

TERMINAL = {"state": "up", "detail": None, "slots": [], "new_slot": False, "unread": False,
            "default": {"target": "terminal", "slot": None}, "cloud_offered": False,
            "cloud_notes_offered": False}


@pytest.fixture
def fake_slots(tmp_path, monkeypatch):
    """The fake slots behind the launcher's seam, read as installed; `fake_slots(...)`
    scripts it, and `fake_slots.calls(name)` lists the calls it got."""
    import launcher_fake_slots as fake

    slots_dir = tmp_path / "fake-slots"
    slots_dir.mkdir()
    monkeypatch.setenv(slots.SLOTS_ENV, "launcher_fake_slots")
    monkeypatch.setenv(fake.DIR, str(slots_dir))
    installed(monkeypatch, "slots")
    fake.reset()

    def plan(**keys):
        (slots_dir / "script.json").write_text(json.dumps(keys))

    plan.calls = lambda name=None: fake.calls(slots_dir, name)
    plan.fake = fake
    return plan


def targets_answer() -> dict:
    status, said, _ = get("/api/targets")
    assert status == 200 and said["state"] == "up" and said["detail"] is None
    return said


def test_targets_list_each_slot_in_number_order_with_its_state_and_hold(fake_slots):
    fake_slots(slots={
        "4": {"state": "missing", "launchable": False},
        "3": {"state": "free", "launchable": False,
              "hold": {"holder": "planner", "until": 1900000000.5}},
        "2": {"state": "ended", "launchable": True},
        "1": {"state": "occupied", "launchable": False},
        "10": {"state": "free", "launchable": True}})
    said = targets_answer()

    def slot(number, state, launchable, holder=None, until=None, choosable=None):
        return {"number": number, "state": state, "launchable": launchable,
                "choosable": launchable if choosable is None else choosable,
                "crashed": False, "holder": holder, "until": until, "taken_by": None,
                "parked": None}

    assert said["slots"] == [
        slot(1, "occupied", launchable=False), slot(2, "ended", launchable=True),
        slot(3, "free", launchable=False, holder="planner", until=1900000000.5),
        slot(4, "missing", launchable=False, choosable=True),
        slot(10, "free", launchable=True)]
    assert said["new_slot"] is True
    assert said["default"] == {"target": "slot", "slot": 2}


def test_the_default_is_a_new_slot_when_none_is_launchable_or_there_is_none(fake_slots):
    fake_slots(slots={"1": {"state": "occupied", "launchable": False},
                      "2": {"state": "free", "launchable": False,
                            "hold": {"holder": "planner", "until": 1900000000.0}}})
    said = targets_answer()
    assert said["new_slot"] is True and said["default"] == {"target": "slot", "slot": None}
    fake_slots()
    assert targets_answer() == {"state": "up", "detail": None, "slots": [], "new_slot": True,
                                "unread": False,
                                "default": {"target": "slot", "slot": None},
                                "cloud_offered": False,
                                "cloud_notes_offered": False}


def test_a_session_with_no_registry_row_is_not_listed(fake_slots):
    fake_slots(slots={"1": {"state": "free", "launchable": True},
                      "2": {"state": "occupied", "launchable": False, "created": None}})
    assert [s["number"] for s in targets_answer()["slots"]] == [1]


def test_a_taken_slot_names_the_launch_the_log_holds_for_it(fake_slots, log):
    time_settings("Asia/Kolkata", "24-hour")
    launched(log, "named", "2026-01-01T09:00:00.000000Z", identity="planner",
             cwd="/src/proj-a")
    launched(log, "bare", "2026-01-01T10:30:00.000000Z", cwd="/src/proj-b")
    launched(log, "called", "2026-01-01T11:00:00.000000Z", identity="planner",
             cwd="/src/proj-a", values={"name": "proj-a-opus-Jan-01 11:00"})
    at = store.parse_time("2026-01-01T10:30:00.000000Z").astimezone(ZoneInfo("Asia/Kolkata"))

    def taken(request_id, state="occupied"):
        return {"state": state, "launchable": state != "occupied",
                "last": {"at": 1.0, "label": f"launcher:{request_id}",
                         "meta": {"request_id": request_id}}}

    fake_slots(slots={"1": taken("named"), "2": taken("bare"), "3": taken("unknown"),
                      "4": {"state": "occupied", "launchable": False},
                      "5": taken("named", state="ended"), "7": taken("called"),
                      "6": {"state": "occupied", "launchable": False,
                            "last": {"at": 1.0, "label": "by hand", "meta": None}}})
    by = {s["number"]: s["taken_by"] for s in targets_answer()["slots"]}
    assert by == {1: {"request_id": "named", "label": "planner"},
                  2: {"request_id": "bare", "label": f"proj-b {at:%H:%M}"},
                  3: None, 4: None, 5: None, 6: None,
                  7: {"request_id": "called", "label": "proj-a-opus-Jan-01 11:00"}}


def test_a_slot_a_launch_started_in_reads_taken_by_that_launch(fake_slots, log, tmp_path):
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", identity="coder")
    fake_slots(slots={"1": {"state": "free", "launchable": True}})
    fake_slots.fake.start(None, ["true"], env={}, cwd=str(tmp_path), label="launcher:r1",
                          meta={"request_id": "r1"}, create=True)
    said = targets_answer()
    assert said["slots"] == [{"number": 1, "state": "occupied", "launchable": False,
                              "choosable": False, "crashed": False,
                              "holder": None, "until": None,
                              "taken_by": {"request_id": "r1", "label": "coder"},
                              "parked": None}]
    assert said["default"] == {"target": "slot", "slot": None}


def test_the_default_is_the_lowest_slot_a_launch_naming_none_takes(fake_slots):
    # A missing slot with no hold is made again at launch, so it is the default before a
    # free one above it; a held missing slot is passed over.
    fake_slots(slots={"1": {"state": "missing", "launchable": False,
                            "hold": {"holder": "planner", "until": None}},
                      "2": {"state": "missing", "launchable": False},
                      "3": {"state": "free", "launchable": True}})
    said = targets_answer()
    assert [(s["number"], s["choosable"]) for s in said["slots"]] == [
        (1, False), (2, True), (3, True)]
    assert said["default"] == {"target": "slot", "slot": 2}
    fake_slots(slots={"1": {"state": "missing", "launchable": False,
                            "hold": {"holder": "planner", "until": None}}})
    assert targets_answer()["default"] == {"target": "slot", "slot": None}


def crashed_slot(request_id: str, **more) -> dict:
    return {"state": "missing", "launchable": False, "crashed": True,
            "last": {"at": 1.0, "label": f"launcher:{request_id}",
                     "meta": {"request_id": request_id}}, **more}


def test_a_slot_the_next_launch_reserves_for_its_crashed_session_is_not_choosable(
        fake_slots, log):
    sid = "5f0c3a1e-7f43-4c8e-9e0a-1d2b3c4d5e6f"
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", target="slot", slot="1",
             session_id=sid)
    store.set_state(log, "r1", "ready")
    launched(log, "r2", "2026-01-01T09:00:00.000000Z", target="slot", slot="2")
    fake_slots(slots={"1": crashed_slot("r1"), "2": crashed_slot("r2"),
                      "3": {"state": "free", "launchable": True}})
    said = targets_answer()
    # Slot 1's session can be restored, so the next launch reserves it; slot 2's launch
    # never learned a session id, so the next launch settles it and may take it.
    assert [(s["number"], s["crashed"], s["choosable"]) for s in said["slots"]] == [
        (1, True, False), (2, False, True), (3, False, True)]
    assert said["default"] == {"target": "slot", "slot": 2}
    # The page's read writes nothing: no hold, no settle, no entry.
    assert fake_slots.calls("hold") == [] and fake_slots.calls("settle") == []
    assert store.open_entries(log) == []


def test_a_park_reservation_names_the_session_it_keeps_the_slot_for(fake_slots, log):
    launched(log, "r1", "2026-01-01T09:00:00.000000Z", target="slot", slot="1",
             identity="planner", session_id="s1")
    entry = store.add_entry(log, park_id="p1", kind="park", by="ann", slot=1,
                            request_id="r1", session_id="s1", harness="codex",
                            outcome="exited")
    fake_slots(slots={"1": {"state": "missing", "launchable": False,
                            "hold": {"holder": entry.holder, "until": None}},
                      "2": {"state": "missing", "launchable": False,
                            "hold": {"holder": "park-other", "until": None}}})
    said = targets_answer()
    assert [(s["holder"], s["until"], s["choosable"], s["parked"]) for s in said["slots"]] == [
        ("park-p1", None, False, {"session_id": "s1", "label": "planner"}),
        ("park-other", None, False, None)]
    assert said["default"] == {"target": "slot", "slot": None}


def test_slots_that_cannot_be_read_offer_the_terminal_and_say_they_are_unread(fake_slots):
    fake_slots(list="error", slots={"1": {"state": "free", "launchable": True}})
    assert targets_answer() == {**TERMINAL, "unread": True}


def test_slots_that_cannot_run_here_offer_no_slot_and_the_terminal(fake_slots):
    fake_slots(supported={"ok": False, "why": "no tmux"},
               slots={"1": {"state": "free", "launchable": True}})
    assert targets_answer() == TERMINAL
    assert fake_slots.calls("list_slots") == []


def test_without_slots_the_default_is_the_terminal_and_slots_is_not_asked(fake_slots,
                                                                         monkeypatch):
    fake_slots(slots={"1": {"state": "free", "launchable": True}})
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda name: False)
    assert targets_answer() == TERMINAL
    assert fake_slots.calls() == []


def test_slots_installed_but_not_loadable_offers_the_terminal(monkeypatch):
    installed(monkeypatch, "slots")
    monkeypatch.setattr(slots, "api", lambda: None)
    assert targets_answer() == TERMINAL


def test_headless_is_never_the_default(fake_slots, monkeypatch):
    for plan in ({}, {"slots": {"1": {"state": "free", "launchable": True}}},
                 {"list": "error"}, {"supported": {"ok": False}}):
        fake_slots(**plan)
        assert targets_answer()["default"]["target"] in ("slot", "terminal")
    monkeypatch.setattr(pagehandlers, "_available", lambda: lambda name: False)
    assert targets_answer()["default"]["target"] == "terminal"


def test_a_failed_targets_read_says_only_the_class(fake_slots, monkeypatch):
    def broken():
        raise RuntimeError("/home/someone/private/registry.json")

    monkeypatch.setattr(fake_slots.fake, "list_slots", broken)
    status, said, raw = get("/api/targets")
    assert status == 200 and said == {
        **TERMINAL, "state": "error", "unread": True,
        "detail": pagehandlers.UNEXPECTED.format("RuntimeError")}
    assert b"someone" not in raw


def test_a_failed_targets_read_without_slots_does_not_say_slots_are_unread(monkeypatch):
    def broken(conn=None):
        raise RuntimeError("no")

    monkeypatch.setattr(pagehandlers, "_available", lambda: broken)
    status, said, _ = get("/api/targets")
    assert status == 200 and (said["state"], said["unread"]) == ("error", False)


# --- the announcement, and the launcher without the UI ---------------------------------------

def test_the_announcement_names_the_page_server_and_the_ui_link():
    from moxi_launcher import module

    assert module.PAGE == "moxi_launcher.page:PAGE"
    assert module.OPTIONAL["ui"].startswith("Home in the browser UI shell")
    found = modules.load("launcher")
    assert found.ok and found.page == module.PAGE


def test_the_announcement_declares_the_home_pieces_the_blocks_and_the_state_and_no_panel():
    from moxi_launcher import module

    # No panel: the launcher's work is on Home, so nothing of it sits in the band.
    places = {
        "agents": "block",
        "launch-names": "block",
        "launches": "block",
        "panel-feed": "block",
        "project-facts": "inline",
        "prompt": "block",
        "queue": "block",
        "queue-row": "block",
        "recent-sessions": "block",
        "running": "block",
        "session-pin": "block",
        "session-titles": "block",
        "sessions": "block",
        "state": "inline",
        "tools": "block",
    }
    assert {name: decl["place"] for name, decl in module.COMPONENTS.items()} == places
    assert module.COMPONENTS["panel-feed"]["panel"] == "right"
    recent = module.COMPONENTS["recent-sessions"]
    assert (recent["panel"], recent["icon"], "home" in recent, "attributes" in recent) == (
        "left", "time", False, False)
    pin = module.COMPONENTS["session-pin"]
    assert (pin["pin_kind"], set(pin["attributes"])) == ("session", {"find", "key"})
    assert {attr["type"] for attr in pin["attributes"].values()} == {"string"}
    facts = module.COMPONENTS["project-facts"]
    assert facts["script"] == "project-facts.js" and "home" not in facts
    assert {name: attr["type"] for name, attr in facts["attributes"].items()} == {
        "projects": "string", "open": "string"}
    assert module.COMPONENTS["sessions"]["home"] is True
    assert "home_as" not in module.COMPONENTS["sessions"]
    assert "attributes" not in module.COMPONENTS["sessions"]
    running = module.COMPONENTS["running"]
    assert (running["title"], running["home"], running["home_as"], running["order"]) == (
        "Sessions", True, "row", 100)
    assert running["attributes"]["open"]["type"] == "bool"
    # The phone's Sessions row alone has `open`.
    assert set(running["attributes"]) == {"open"}
    # Running, Agents and the tool boxes take Home's facts. The two name components give facts.
    assert {name for name, decl in module.COMPONENTS.items() if "about" in decl} == {
        "agents",
        "launch-names",
        "running",
        "session-titles",
        "tools",
    }
    names = module.COMPONENTS["launch-names"]
    assert (names["home"], names["home_as"], names["about"]) == (True, "facts", "session")
    assert "attributes" not in names
    # sessions gives the name typed in the harness at `order` 30, and the lower order wins.
    assert names["order"] > 30
    titles = module.COMPONENTS["session-titles"]
    assert (titles["home"], titles["home_as"], titles["about"], titles["order"]) == (
        True, "facts", "session", 25)
    assert titles["script"] == names["script"] == "launch-names.js"
    assert "attributes" not in titles
    assert running["about"] == "session"
    # The tool boxes turn Home's desk layout on, and take facts of sessions and of harnesses.
    assert module.COMPONENTS["tools"] == {
        "script": "tools.js", "title": "Sessions", "contract": 1, "place": "block", "home": True,
        "home_as": "tools", "about": ["session", "harness"], "order": 10,
        "doc": "A box per tool: its plan meters, its running sessions and the queued jobs for it alone"}
    agents = module.COMPONENTS["agents"]
    assert (agents["title"], agents["home"], agents["home_as"], agents["order"], agents["about"]) == (
        "Agents", True, "agents", 10, "session")
    assert "attributes" not in agents
    # The Launches section stands last on the desk, in its log section, with no attribute.
    launches = module.COMPONENTS["launches"]
    assert (launches["title"], launches["home"], launches["home_as"], launches["order"]) == (
        "Launches", True, "log", 999)
    assert "attributes" not in launches
    queued = module.COMPONENTS["queue"]
    assert (queued["title"], queued["home"]) == ("Queue", True)
    assert "home_as" not in queued and "order" not in queued
    assert queued["attributes"]["open"]["type"] == "bool"
    # The queue keeps its block on the Modules page; Home's Queue row is a component of its
    # own, after usage's row and before Health's.
    row = module.COMPONENTS["queue-row"]
    assert (row["title"], row["home"], row["home_as"], row["order"]) == ("Queue", True, "row", 400)
    assert "attributes" not in row and "about" not in row
    assert module.OPTIONAL["sessions"].startswith("The latest thing said in each running")
    assert module.COMPONENTS["state"]["attributes"] == {
        "session": {"type": "string", "required": True, "doc": "a session id"}}
    for decl in module.COMPONENTS.values():
        assert decl["contract"] == 1
        assert decl["title"].strip() and "\n" not in decl["doc"]
    found = modules.load("launcher")
    assert found.ok and set(found.components) == set(places)


def test_each_components_script_is_a_built_asset_that_defines_its_element():
    from moxi_launcher import module

    assets = loopback().export(page.PAGE)["assets"]
    for name, decl in module.COMPONENTS.items():
        # The shell places a component only when its script is one of the page's assets.
        assert decl["script"] in assets
        text = (WEB / decl["script"]).read_text(encoding="utf-8")
        # Each imports only the shared client, by its absolute URL, and defines its
        # element once. Only an import's or an export's `from` is read: page text that
        # ends in "from" is not one.
        sources = set(re.findall(r'\b(?:import|export)\b[^"`;]*?\bfrom\s*"([^"]+)"', text))
        assert sources == {"/m/ui/client.js"}, (name, sources)
        assert re.search(r'\bimport\s*"', text) is None
        assert re.search(r"\bimport\s*\(", text) is None
        assert f'"moxi-launcher-{name}"' in text and "customElements.get(" in text
        # Its own Lit, with Lit's licence kept at the end, in each that draws.
        if decl["script"] not in ("launch-names.js", "panel-feed.js", "project-facts.js"):
            assert "lit-html" in text and "SPDX-License-Identifier: BSD-3-Clause" in text


def test_the_components_reach_data_only_through_their_routes_and_topics():
    sessions = (WEB / "sessions.js").read_text(encoding="utf-8")
    state = (WEB / "state.js").read_text(encoding="utf-8")
    for text in (sessions, state):
        assert '"launcher","sessions"' in text
        assert "fetch(" not in text and "WebSocket" not in text and "EventSource" not in text
    assert '"api/state"' in sessions and '"api/launches"' in sessions
    assert '"launcher","launches"' in sessions
    assert "api/state?session=" in state
    # The phone's Sessions row reads its one route and, with no stream there, follows no
    # topic.
    running = (WEB / "running.js").read_text(encoding="utf-8")
    assert '"api/running"' in running and '"launcher","running"' not in running
    assert "api/keep-warm" not in running and "Keep warm" not in running
    assert "fetch(" not in running and "WebSocket" not in running
    assert "EventSource" not in running
    # The names for Home come from the same route, and follow its topic.
    names = (WEB / "launch-names.js").read_text(encoding="utf-8")
    assert '"api/running"' in names and '"launcher","running"' in names
    assert set(re.findall(r'"(api/[a-z-]+)', names)) == {"api/running"}
    assert "fetch(" not in names and "WebSocket" not in names and "EventSource" not in names
    # The desk's tool boxes read what runs, the queue and the launch log, follow their three
    # topics, and act on nothing.
    tools = (WEB / "tools.js").read_text(encoding="utf-8")
    for route in ("api/running", "api/queue", "api/launches"):
        assert f'"{route}"' in tools, route
    for topic in ("running", "queue", "launches"):
        assert re.search(rf'\w\(\w+(?:\.\w+)?,"{topic}"\)', tools), topic
    for act in ("api/queue-hold", "api/queue-release", "api/queue-remove", "api/launch\"", "api/keep-warm"):
        assert act not in tools, act
    assert "fetch(" not in tools and "WebSocket" not in tools and "EventSource" not in tools
    # Home's Queue row reads the queue's one route and follows its topic, and acts on
    # nothing.
    queue_row = (WEB / "queue-row.js").read_text(encoding="utf-8")
    assert '"api/queue"' in queue_row and '"launcher","queue"' in queue_row
    for act in ("api/queue-hold", "api/queue-release", "api/queue-remove", "api/queue-tick"):
        assert act not in queue_row, act
    assert "fetch(" not in queue_row and "WebSocket" not in queue_row
    assert "EventSource" not in queue_row
    # Home's Launches row reads the launch log and the live launches' states,
    # follows both topics, and places a state per opened live launch.
    launches = (WEB / "launches.js").read_text(encoding="utf-8")
    for route in ("api/launches", "api/state"):
        assert f'"{route}"' in launches, route
    assert '"launcher","launches"' in launches and '"launcher","sessions"' in launches
    assert '"launcher","state"' in launches
    assert "fetch(" not in launches and "WebSocket" not in launches
    assert "EventSource" not in launches
    # Home's Agents section reads the agents, the places and the presets, saves a seat
    # preset for New agent, and follows the launch log's topic.
    agents = (WEB / "agents.js").read_text(encoding="utf-8")
    for route in ("api/agents?limit=", "api/places", "api/presets", "api/preset"):
        assert f'"{route}' in agents or f"`{route}" in agents, route
    assert '"launcher","launches"' in agents
    assert "fetch(" not in agents and "WebSocket" not in agents
    assert "EventSource" not in agents
    # The Projects page's facts read the launcher's own routes through the client and
    # follow only its own topic.
    facts = (WEB / "project-facts.js").read_text(encoding="utf-8")
    for route in ("api/running", "api/presets", "api/last?", "api/name?"):
        assert f'"{route}' in facts or f"`{route}" in facts, route
    # The Launch line names presets only, so the facts read no catalog.
    assert "api/catalog" not in facts
    assert '"launcher",' in facts and '"running"' in facts
    assert "fetch(" not in facts and "WebSocket" not in facts and "EventSource" not in facts
    # Home's box reads and acts only through the launcher's own routes, and draws its
    # Options with the shell's one form renderer.
    prompt = (WEB / "prompt.js").read_text(encoding="utf-8")
    assert "fetch(" not in prompt and "WebSocket" not in prompt and "EventSource" not in prompt
    for route in ("api/catalog", "api/presets", "api/form", "api/preview", "api/launch",
                  "api/resume", "api/running"):
        assert f'"{route}' in prompt, route
    assert "moxi-ui-form" in prompt
    # Red is drawn with the theme's error colour; a live session that's fine with its live
    # colour.
    for text in (sessions, state):
        assert "var(--moxi-error)" in text and "var(--moxi-live)" in text


WITHOUT_UI = textwrap.dedent("""\
    import contextlib
    import io
    import json
    import sys

    # As if the UI shell weren't installed.
    sys.modules["moxi_ui"] = None

    import moxi_launcher.api
    import moxi_launcher.cachetimers
    import moxi_launcher.cli
    import moxi_launcher.doctor
    import moxi_launcher.job
    import moxi_launcher.listeners
    import moxi_launcher.module
    from moxi_dev.contract import check

    with contextlib.redirect_stdout(io.StringIO()) as printed:
        code = moxi_launcher.cli.main(["catalog", "--json"], prog="moxi launcher")
    rows = len(json.loads(printed.getvalue()))
    loaded = sorted(name for name in sys.modules
                    if name in ("moxi_launcher.page", "moxi_launcher.pagehandlers")
                    or name.startswith("moxi_ui."))
    try:
        import moxi_launcher.page
    except ImportError as err:
        refused = str(err)
    else:
        refused = None
    findings = [str(finding) for finding in check(sys.argv[1])]
    print(json.dumps({"code": code, "rows": rows, "loaded": loaded, "refused": refused,
                      "findings": findings}))
""")


def test_the_launcher_works_without_the_ui(tmp_path):
    done = subprocess.run([sys.executable, "-P", "-c", WITHOUT_UI, str(ROOT)], cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["code"] == 0 and out["rows"] > 0
    assert out["loaded"] == []
    assert out["refused"].startswith("the launcher's page server needs the ui module")
    assert out["findings"] == []
