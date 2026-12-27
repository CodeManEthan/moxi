"""usage's page server in process, through loopback's strict app, and usage without the UI.

Loopback is reached as the page reaches it, through `moxi.modules.load`: usage's
distribution doesn't require it, so its tests don't import it either. The app runs behind
`guard` with an upstream profile, as the runner serves it, with strict projection, so a
handler that sends a key its route doesn't declare, or a value of another type, fails
here. No test starts Codex: the pull through turns is a fake.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
import sqlite3
import subprocess
import sys
import textwrap
import threading
import time
import tomllib
from importlib import metadata
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import pytest

import moxi.store
from moxi import modules, times
from moxi.paths import Layout
from moxi_dev.testing import PROC_WAIT_S
from moxi_sessions import api as sessions
from moxi_usage import (index, limits, models, page, pagehandlers, readings, reports, store,
                        thresholds)
from moxi_usage import api as usage_api
from moxi_usage.readings import Reading

from conftest import doc, write_config
from test_reports import (at, one_session_index, request, requests_index, source,
                          table)
from test_restart_point import MODEL as POINT_MODEL
from test_restart_point import table as point_table

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "T" * 43
SERVER_ID = "0123456789abcdef0123456789abcdef"
PORT = 4321
ClaudeTranscript = sessions.testing.ClaudeTranscript
#: The page's own call to the sessions module, which every test but one stands in for.
ASK_SESSIONS = pagehandlers._session_facts
usage = sessions.testing.usage


def loopback():
    found = modules.load("ui", interface=3)
    assert found.ok, found.reason
    return found.api.loopback


@pytest.fixture(autouse=True)
def fresh_handlers(monkeypatch):
    """Each test logs each failure class anew and starts its own feed."""
    monkeypatch.setattr(pagehandlers, "_logged", set())
    monkeypatch.setattr(pagehandlers, "_current", None)


@pytest.fixture(autouse=True)
def turns(monkeypatch):
    """turns installed, with no pull to make: a stale Codex reading is never pulled."""
    monkeypatch.setattr(limits, "_turns_available", lambda: True)
    monkeypatch.setattr(limits, "_puller", lambda: (None, "the test makes no pull"))


class Names:
    """The sessions module as the page asks it. It holds the sessions of `held`, by
    `(harness, session id)`, each a dict of the name, folder and start it gives; it
    lists every root whole but those of the harnesses in `unlisted`; it raises `error`
    when one is set. `asked` holds the keys of each call."""

    def __init__(self):
        self.held: dict[tuple[str, str], dict] = {}
        self.unlisted: list[str] = []
        self.error: Exception | None = None
        self.asked: list[list[tuple[str, str]]] = []

    def facts(self, keys):
        self.asked.append(list(keys))
        if self.error is not None:
            raise self.error
        return {"sessions": [{"harness": harness, "session": sid, "name": None,
                              "folder": None, "started": None,
                              **self.held[harness, sid]}
                             for harness, sid in keys if (harness, sid) in self.held],
                "roots": [{"harness": harness, "root": f"/roots/{harness}", "reason": None}
                          for harness in self.unlisted]}


@pytest.fixture(autouse=True)
def names(monkeypatch):
    """No test reads this process's kept list of sessions: the page asks a stand-in,
    which holds no session unless the test gives it one."""
    found = Names()
    monkeypatch.setattr(pagehandlers, "_session_facts", found.facts)
    return found


def ref(harness, session_id, *, name=None, work_dir=None, started=None, known=False):
    return {"harness": harness, "session_id": session_id, "name": name, "folder": work_dir,
            "started": started, "known": known}


@pytest.fixture
def seeded(monkeypatch):
    """The reports' one-session index (two Claude sessions, an OpenCode parent with its
    child), priced by the reports' test table, last passed at a known time."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        one_session_index(conn)
        with moxi.store.transaction(conn):
            store.set_meta(conn, store.META_LAST_PASS, str(LAST_PASS))
    finally:
        conn.close()


LAST_PASS = at("2026-10-04T08:00")


# --- driving the app ----------------------------------------------------------------------

def served():
    lb = loopback()
    inner = lb.app(page.PAGE, module="usage", server_id=SERVER_ID, strict=True)
    profile = lb.upstream(lb.build_table(page.PAGE)[0], token=TOKEN, port=PORT)
    return lb.guard(inner, lambda: profile)


def scope(path: str, query: bytes = b"", method: str = "GET") -> dict:
    headers = [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())]
    if method == "POST":
        headers.append((b"content-type", b"application/json"))
    return {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": method,
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": query, "headers": headers, "state": {},
    }


async def ask(app, path: str, query: dict | None = None, *,
              method: str = "GET", body: dict | None = None) -> tuple[int, dict | None]:
    sent = {"status": 0, "body": b""}
    asked = [False]
    request_body = json.dumps(body or {}).encode("utf-8") if method == "POST" else b""

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": request_body, "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    raw = urlencode(query or {}).encode("ascii")
    await app(scope(path, raw, method), receive, send)
    return sent["status"], json.loads(sent["body"]) if sent["body"] else None


def get(path: str, **query) -> dict:
    status, body = asyncio.run(ask(served(), path, query))
    assert status == 200, body
    return body


def refused(path: str, **query) -> str:
    status, body = asyncio.run(ask(served(), path, query))
    assert status == 422, body
    return body["refused"]


class Stream:
    """One open stream on the app: its events as `(name, data)`, heartbeats left out."""

    def __init__(self, app, topics: str):
        self.status = 0
        self._gone = asyncio.Event()
        self._chunks: asyncio.Queue[bytes] = asyncio.Queue()
        self._buffer = b""
        first = [True]

        async def receive():
            if first[0]:
                first[0] = False
                return {"type": "http.request", "body": b"", "more_body": False}
            await self._gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                self.status = message["status"]
            elif message["type"] == "http.response.body":
                await self._chunks.put(message.get("body", b""))

        query = f"topics={topics}".encode("ascii")
        self.task = asyncio.get_running_loop().create_task(
            app(scope("/api/events", query), receive, send))

    async def next(self, timeout: float) -> tuple[str, dict]:
        async with asyncio.timeout(timeout):
            while True:
                while b"\n\n" not in self._buffer:
                    self._buffer += await self._chunks.get()
                block, _, self._buffer = self._buffer.partition(b"\n\n")
                if block.startswith(b":"):
                    continue
                fields = dict(line.split(": ", 1) for line in block.decode().split("\n"))
                return fields["event"], json.loads(fields["data"])

    async def none_within(self, seconds: float) -> bool:
        try:
            await self.next(seconds)
        except TimeoutError:
            return True
        return False

    async def close(self) -> None:
        self._gone.set()
        async with asyncio.timeout(3):
            await self.task


async def until(check, timeout: float = PROC_WAIT_S) -> None:
    async with asyncio.timeout(timeout):
        while not check():
            await asyncio.sleep(0.01)


# --- the table ------------------------------------------------------------------------------

def test_the_gate_matrix_passes():
    assert loopback().gate_matrix(page.PAGE)


FILTERS = {"since", "until", "harness", "project", "folder", "model", "utc"}


def test_each_route_declares_exactly_the_keys_it_reads_and_one_is_the_gateways():
    exported = loopback().export(page.PAGE)
    routes = {route["path"]: route for route in exported["routes"]}
    assert {path: (r["kind"], set(r["query"]), r["stream"]) for path, r in routes.items()} == {
        "/api/limits": ("read", set(), False),
        "/api/window": ("read", {"harness", "limit_id", "minutes"}, False),
        "/api/readings": ("read", {"harness", "limit_id", "minutes"}, False),
        "/api/per-percent": ("read", {"harness", "limit_id", "minutes"}, False),
        "/api/periods": ("read", {"harness", "limit_id", "minutes", "count"}, False),
        "/api/daily": ("read", {"by", *FILTERS}, False),
        "/api/sessions": ("read", {"top", "skip", "sort", "order", "q", *FILTERS}, False),
        "/api/session": ("read", {"session", *FILTERS}, False),
        "/api/projects": ("read", {"by", *FILTERS}, False),
        "/api/models": ("read", FILTERS, False),
        "/api/terms": ("read", {"by", "session", *FILTERS}, False),
        "/api/requests": ("read", {"session", "agent", *FILTERS}, False),
        "/api/prices": ("read", {"models", "providers", "q"}, False),
        "/api/status": ("read", set(), False),
        "/api/skill-loads": ("read", {"tz"}, False),
        "/api/restart-point": ("read", {"harness", "session", "agent"}, False),
        "/api/cost": ("read", set(), False),
        "/api/summary": ("read", set(), False),
        "/api/pass": ("act", set(), False),
        "/api/model-price": ("act", set(), False),
        "/api/events": ("read", set(), True),
    }
    assert {path for path, route in routes.items() if route["gateway"]} == {"/api/summary"}
    assert not any(route["confirmed"] for route in routes.values())
    assert routes["/api/session"]["query"]["session"]["required"]
    assert all(key["required"] for key in routes["/api/window"]["query"].values())
    for path in ("/api/readings", "/api/per-percent"):
        assert all(key["required"] for key in routes[path]["query"].values())
    assert routes["/api/requests"]["query"]["session"]["required"]
    assert routes["/api/restart-point"]["query"]["harness"]["required"]
    assert routes["/api/restart-point"]["query"]["session"]["required"]
    assert not routes["/api/restart-point"]["query"]["agent"]["required"]
    assert not routes["/api/terms"]["query"]["session"]["required"]
    assert list(routes["/api/events"]["topics"]) == ["limits", "index"]
    assert routes["/api/pass"]["body"] == {}
    price = routes["/api/model-price"]["body"]
    assert set(price) == {"id", "input", "output", "cache_read", "cache_write_5m",
                          "cache_write_1h"}
    assert all(price[name]["required"] for name in ("id", "input", "output"))
    assert not any(price[name]["required"] for name in
                   ("cache_read", "cache_write_5m", "cache_write_1h"))
    assert page.HARNESSES == reports.HARNESSES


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


def test_every_path_carries_the_path_mark_and_every_title_the_redact_mark():
    exported = loopback().export(page.PAGE)
    marks: dict[str, dict[str, str]] = {}
    for route in exported["routes"]:
        shapes = route["returns"] or route["topics"]
        marks[route["path"]] = {}
        for key, shape in shapes.items():
            marks[route["path"]].update(_marks(shape, key))

    def marked(path, mark):
        return {at for at, m in marks[path].items() if m == mark}

    assert marked("/api/sessions", "path") == {"rows[].cwd", "rows[].folder"}
    assert marked("/api/session", "path") == {"ref.folder"}
    assert marked("/api/window", "path") == {"readings.last.session.folder",
                                             "used.rows[].folder"}
    assert marked("/api/projects", "path") == {"rows[].cwd", "home"}
    assert marked("/api/status", "path") == {
        "lanes[].root", "lanes[].unreadable[].path", "lanes[].imports_path",
        "total.held_rows[].path", "total.duplicate_rows[].path",
        "total.duplicate_rows[].of_path"}
    assert marked("/api/skill-loads", "path") == {"rows[].dir", "missing[].dir"}
    assert marked("/api/skill-loads", "redact") == set()
    for path in ("/api/limits", "/api/daily", "/api/models", "/api/cost", "/api/summary",
                 "/api/terms", "/api/requests", "/api/prices", "/api/restart-point",
                 "/api/pass", "/api/model-price", "/api/events"):
        assert marked(path, "path") == set(), path
    assert marked("/api/restart-point", "redact") == {
        "reason", "marks[].reason"}
    assert marked("/api/sessions", "redact") == {"filters[].value", "index.note",
                                                 "rows[].name", "rows[].marks_reason"}
    assert {"rows[].title", "ref.name", "marks_reason"} <= marked("/api/session", "redact")
    assert marked("/api/window", "redact") == {"readings.last.session.name",
                                               "used.rows[].name"}


def test_the_page_serves_its_six_components_and_the_build_stamp():
    assert loopback().export(page.PAGE)["assets"] == ["build-stamp.txt", "cost.js", "limits.js",
                                                      "page.js", "project-facts.js", "row.js",
                                                      "session-facts.js"]


def test_the_announcement_offers_the_page_its_blocks_its_row_and_the_ui_extra():
    from moxi_usage import module

    assert module.PAGE == "moxi_usage.page:PAGE"
    assert module.OPTIONAL["ui"] == ("the usage page, with its limits and cost blocks and its "
                                     "row on Home, in the browser UI shell")
    assert {name: (c["place"], c.get("home", False), c["script"])
            for name, c in module.COMPONENTS.items()} == {
        "page": ("page", False, "page.js"), "limits": ("block", True, "limits.js"),
        "cost": ("block", True, "cost.js"), "row": ("block", True, "row.js"),
        "project-facts": ("inline", False, "project-facts.js"),
        "session-facts": ("block", True, "session-facts.js")}
    row = module.COMPONENTS["row"]
    assert (row["title"], row["home_as"], row["order"]) == ("Usage", "row", 300)
    facts = module.COMPONENTS["project-facts"]
    assert facts["contract"] == 1 and set(facts["attributes"]) == {"projects", "open"}
    assert all(spec["type"] == "string" for spec in facts["attributes"].values())
    found = modules.load("usage", interface=1)
    assert found.ok and found.page == module.PAGE
    session = module.COMPONENTS["session-facts"]
    assert (session["home_as"], session["about"], session["order"], session["contract"]) == (
        "facts", "session", 40, 1)
    assert set(found.components) == {"page", "limits", "cost", "row", "project-facts", "session-facts"}


def test_usage_offers_interfaces_1_to_22_and_no_other():
    from moxi_usage import api, module

    assert module.INTERFACES == set(range(1, 23))
    for interface in range(1, 23):
        found = modules.load("usage", interface=interface)
        assert found.ok, found.reason
        assert found.api is api
    # a number this version leaves out is refused, and the reason names it
    for missing in (0, 23):
        refused = modules.load("usage", interface=missing)
        assert not refused.ok and refused.api is None
        assert refused.reason.endswith(f"the caller speaks {missing}")
    # what interface 19 gives is the usage points' present shape
    assert callable(api.job_usage_points) and "PointBounds" in api.__all__
    # what interface 16 adds is the name of the launch's usage_cli stamp and its words
    assert (api.CLI_ENV, api.CLI_OFF, api.CLI_OWN, api.CLI_ALL) == (
        "MOXI_USAGE_CLI", "off", "own", "all")
    # what interface 17 adds is the account a launch's own sessions root belongs to
    assert callable(api.observed_account)
    # what interface 15 adds is the read-only stored sign-in reads
    assert callable(api.signin_state) and callable(api.signin_states)
    assert "state" in api.SigninResult.__slots__
    # what interface 13 adds is the commit switch's stamp
    assert api.STOP_AT_COMMIT_ENV == "MOXI_USAGE_STOP_AT_COMMIT"
    # what interface 11 adds is the stop's hand-in: the round folder's stamp and two reads
    assert api.STOP_ROOT_ENV == "MOXI_USAGE_STOP_ROOT"
    assert callable(api.hand_in) and callable(api.stop_state)
    # what interface 12 adds: the passive job protocol and account helpers
    assert callable(api.begin_job) and callable(api.finish_job)
    assert callable(api.account_home) and callable(api.state_home)
    assert api.ACCOUNT_ENV == "MOXI_USAGE_ACCOUNT"
    # what interface 10 adds is the skills report and its one-object answer
    assert "skills" in api.KINDS and callable(api.skills_answer)
    # what interface 9 adds is the queue stop's stamps and fired-purpose reading
    assert callable(api.fired_purposes)
    assert api.session_readers() == (
        "claude", "codex", "opencode", "muse", "grok", "antigravity", "pi", "copilot")
    assert (api.STOP_HANDOFF_ENV, api.STOP_WAY_OUT_ENV) == (
        "MOXI_USAGE_STOP_HANDOFF", "MOXI_USAGE_STOP_WAY_OUT")
    assert api.QUEUE_STOP_WAY_OUT == "queue"
    # what interface 7 adds is usage's state-root variable
    assert api.STATE_HOME_ENV == "MOXI_USAGE_STATE_HOME"
    # what interface 6 adds is there to call: the room answer
    assert callable(api.room) and callable(api.rule) and callable(api.check_rule)
    assert api.windows("claude") == ("5h", "7d")
    assert api.windows("grok") == ("7d",)
    # what interface 5 adds is there to call: the page's reads of a window and a session
    assert callable(api.readings) and callable(api.per_percent) and callable(api.periods)
    assert callable(api.session_resume) and "dollars" in api.Resume.__dataclass_fields__
    # what interface 4 adds is there to call: a session's own restart point
    assert callable(api.session_restart_point)
    # what interface 3 adds is there to call: the stop's stamps and the multiple form
    assert (api.STOP_AT_ENV, api.STOP_HANDOFFS_ENV) == ("MOXI_USAGE_STOP_AT",
                                                        "MOXI_USAGE_STOP_HANDOFFS")
    assert api.cost_multiple("2.5x") == 2.5
    # what interface 2 adds is there to call: the folder filter and projects by folder
    assert reports.report("projects", by="folder", work_dir="/w/app", fresh=False).rows == []
    assert "opened" in limits.Row.__dataclass_fields__
    assert reports.report("terms", fresh=False).total["saving"] is None


#: A `moxi usage` command as the page's sources and the README name one: the verb (or
#: verbs, as `daily|monthly`), and `update` after `prices`.
NAMED = re.compile(r"moxi\s+usage\s+([a-z][a-z|-]*)(?:\s+(update)\b)?")


def test_every_command_the_page_or_readme_names_is_a_verb_of_the_cli(capsys):
    from moxi_usage import cli

    sources = [*sorted((ROOT / "web" / "src").glob("*.ts")), ROOT / "README.md",
               *(ROOT / "src" / "moxi_usage" / name
                 for name in ("page.py", "pagehandlers.py", "reports.py"))]
    named = {(verb, update) for path in sources
             for first, update in NAMED.findall(path.read_text(encoding="utf-8"))
             for verb in first.split("|")}
    assert ("index", "") in named and ("prices", "update") in named
    for verb, update in sorted(named):
        argv = [verb, *([update] if update else []), "--help"]
        with pytest.raises(SystemExit) as done:
            cli.main(argv)
        assert done.value.code == 0, (argv, capsys.readouterr().err)
    capsys.readouterr()


def test_the_export_command_reads_the_page(tmp_path):
    done = subprocess.run([sys.executable, "-P", "-m", "moxi_ui.loopback.export", "usage"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)["usage"]
    assert out["ok"], out
    assert [r["path"] for r in out["export"]["routes"]] == [
        r.path for r in page.PAGE.routes]


# --- the reports ----------------------------------------------------------------------------

SUM_KEYS = set(page.SUMS)
ROW_KEYS = set(page.ROW_SUMS)


def test_daily_sends_each_day_and_model_with_its_sums_and_flags(seeded):
    body = get("/api/daily", utc="true")
    assert body["by"] == "day" and body["tz"] == "UTC"
    assert (body["since"], body["until"], body["filters"]) == (None, None, [])
    assert body["index"] == {"passed": False, "last_pass": LAST_PASS,
                             "note": "no pass ran first; this report reads the index as "
                                     "it is"}
    days = sorted({row["period"] for row in body["rows"]})
    assert days == ["2026-10-01", "2026-10-02", "2026-10-03"]
    assert set(body["rows"][0]) == {"period", "model", *ROW_KEYS}
    assert set(body["total"]) == SUM_KEYS
    unpriced = [row for row in body["rows"] if row["model"] == "mystery-9"]
    assert [(r["cost"], r["unknown"], r["complete"]) for r in unpriced] == [
        (None, ["cost"], False)]
    assert unpriced[0]["unpriced_models"] == ["mystery-9"]
    unknown = [row for row in body["rows"] if row["unknown_rows"]]
    assert unknown and not any(row["complete"] for row in unknown)
    assert body["unpriced_models"] == ["mystery-9"]
    assert body["total"]["requests"] == sum(row["requests"] for row in body["rows"])
    direct = reports.report("daily", tz="UTC", fresh=False).total
    assert body["total"]["cost"] == pytest.approx(direct["cost"])


def test_monthly_sends_months_and_filters_come_as_a_list(seeded):
    body = get("/api/daily", by="month", utc="true", harness="claude", model="m-a")
    assert body["by"] == "month"
    assert {row["period"] for row in body["rows"]} == {"2026-10"}
    assert {row["model"] for row in body["rows"]} == {"m-a"}
    assert body["filters"] == [{"name": "harness", "value": "claude"},
                               {"name": "model", "value": "m-a"}]


def test_a_range_is_two_days_included_and_an_empty_day_leaves_its_end_open(seeded):
    body = get("/api/daily", since="2026-10-02", until="2026-10-02", utc="true")
    assert {row["period"] for row in body["rows"]} == {"2026-10-02"}
    assert body["since"] == at("2026-10-02T00:00")
    assert body["until"] == at("2026-10-03T00:00")
    assert get("/api/daily", since="", utc="true")["since"] is None


def test_days_are_the_servers_days_in_the_shown_zone_without_utc(seeded):
    body = get("/api/daily")
    assert body["tz"] == times.read().zone_name
    expected = reports.report("daily", fresh=False).as_dict()
    assert [row["period"] for row in body["rows"]] == [row["day"] for row in expected["rows"]]


def test_a_bad_argument_is_refused_with_the_reports_words(seeded):
    assert "is not a date" in refused("/api/daily", since="yesterday")
    assert "before --since" in refused("/api/sessions", since="2026-10-03",
                                       until="2026-10-01")
    assert "1 or more" in refused("/api/sessions", top="0")
    assert "0 or more" in refused("/api/sessions", skip="-1")
    for top in ("501", "1001"):
        status, body = asyncio.run(ask(served(), "/api/sessions", {"top": top}))
        assert status == 400
    # a page reads up to 500 sessions
    status, _body = asyncio.run(ask(served(), "/api/sessions", {"top": "500"}))
    assert status == 200


def test_sessions_send_the_top_by_cost_and_how_many_more(seeded):
    body = get("/api/sessions", utc="true")
    assert (body["top"], body["skip"], body["count"], body["more"]) == (200, 0, 3, 0)
    costs = [row["cost"] for row in body["rows"]]
    assert costs == sorted(costs, reverse=True) and len(costs) == 3
    first = body["rows"][0]
    assert set(first) == {"harness", "session_id", "name", "folder", "started", "known",
                          "cwd", "project", "models", "first_ts", "last_ts", "turns",
                          "subagent_share", "context", "marks", "marks_reason",
                          *ROW_KEYS}
    s1 = next(row for row in body["rows"] if row["session_id"] == "s1")
    assert (s1["cwd"], s1["harness"]) == ("/w/app", "claude")
    assert s1["models"] == ["m-a", "m-b", "mystery-9"]
    two = get("/api/sessions", top="2", utc="true")
    assert (len(two["rows"]), two["top"], two["count"], two["more"]) == (2, 2, 3, 1)
    assert two["rows"] == body["rows"][:2]


@pytest.fixture
def many(monkeypatch):
    """Sessions whose order every part of the rule decides: two priced apart, five that
    tie on cost and tokens (three with ids across two harnesses, two files with no
    session id), and one no price reaches."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    t = at("2026-10-01T12:00")

    def claude(sid, *found, **fields):
        source(conn, f"/p/{sid}.jsonl", list(found), session_id=sid, **fields)

    conn = store.open_index()
    try:
        claude("dear", request("d1", t, input_tokens=9000), request("d2", t + 600, input_tokens=40_000),
               cwd="/w/app")
        claude("mid", request("m1", t + 60, input_tokens=5000), cwd="/w/app")
        claude("tie-b", request("b1", t + 120), cwd="/w/tool")
        claude("tie-a", request("a1", t + 180), cwd="/w/tool")
        source(conn, "/c/tie.jsonl", [request("c1", t + 240, harness="codex")],
               lane="codex", harness="codex", session_id="tie-a", rank=1, cwd="/w/tool")
        claude("unpriced", request("u1", t + 300, model="mystery-9", input_tokens=90_000),
               cwd="/w/app")
        source(conn, "/p/loose-2.jsonl", [request("l2", t + 420)], session_id=None,
               cwd="/w/loose-b")
        source(conn, "/p/loose-1.jsonl", [request("l1", t + 360)], session_id=None,
               cwd="/w/loose-a")
    finally:
        conn.close()


def keys_of(body):
    return [(row["harness"], row["session_id"] or row["cwd"]) for row in body["rows"]]


ORDER = [("claude", "dear"), ("claude", "mid"), ("claude", "tie-a"), ("codex", "tie-a"),
         ("claude", "tie-b"), ("claude", "/w/loose-a"), ("claude", "/w/loose-b"),
         ("claude", "unpriced")]


def test_sessions_come_by_cost_then_session_id_then_harness(many):
    body = get("/api/sessions", utc="true")
    assert keys_of(body) == ORDER
    assert (body["count"], body["more"], body["skip"]) == (8, 0, 0)
    costs = [row["cost"] for row in body["rows"]]
    assert costs[2:7] == [costs[2]] * 5 and costs[-1] is None
    assert costs[0] > costs[1] > costs[2]
    # an unpriced session is last however many tokens it holds
    assert body["rows"][-1]["tokens"] > body["rows"][0]["tokens"]
    # no request carries a turn id: each session counts 0 turns
    assert [row["turns"] for row in body["rows"]] == [0] * 8


def test_sessions_of_one_cost_come_by_session_id_whatever_their_tokens(monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    t = at("2026-10-01T12:00")
    conn = store.open_index()
    try:
        # $0.0045 each: 1,000 in and 100 out of m-a; 4,500 in and no out of m-b
        source(conn, "/p/few.jsonl", [request("f1", t)], session_id="a-few")
        source(conn, "/p/more.jsonl", [request("m1", t, model="m-b", input_tokens=4500, output=0)],
               session_id="z-more")
    finally:
        conn.close()
    body = get("/api/sessions", utc="true")
    assert [row["cost"] for row in body["rows"]] == [pytest.approx(0.0045)] * 2
    assert [row["session_id"] for row in body["rows"]] == ["a-few", "z-more"]


def test_skip_and_top_cut_the_order_and_count_and_more_say_what_is_left(many):
    whole = get("/api/sessions", utc="true")["rows"]
    seen = []
    for skip in (0, 3, 6):
        body = get("/api/sessions", top="3", skip=str(skip), utc="true")
        assert (body["top"], body["skip"], body["count"]) == (3, skip, 8)
        assert body["rows"] == whole[skip:skip + 3]
        assert body["more"] == 8 - skip - len(body["rows"])
        seen += keys_of(body)
    assert seen == ORDER
    past = get("/api/sessions", top="3", skip="8", utc="true")
    assert (past["rows"], past["count"], past["more"]) == ([], 8, 0)
    assert get("/api/sessions", top="3", skip="50", utc="true")["more"] == 0
    # the total is the range's whichever rows are sent
    assert past["total"] == get("/api/sessions", utc="true")["total"]
    assert get("/api/sessions", folder="/w/tool", top="1", skip="1")["count"] == 3


def test_sessions_sort_by_a_column_either_way_and_page_in_that_order(many):
    assert keys_of(get("/api/sessions", sort="cost", order="desc", utc="true")) == ORDER
    # least first, ties by session id then harness either way, and an unpriced row last
    # either way
    assert keys_of(get("/api/sessions", sort="cost", order="asc", utc="true")) == [
        ("claude", "tie-a"), ("codex", "tie-a"), ("claude", "tie-b"), ("claude", "/w/loose-a"),
        ("claude", "/w/loose-b"), ("claude", "mid"), ("claude", "dear"), ("claude", "unpriced")]
    started = [("claude", "dear"), ("claude", "mid"), ("claude", "tie-b"), ("claude", "tie-a"),
               ("codex", "tie-a"), ("claude", "unpriced"), ("claude", "/w/loose-a"),
               ("claude", "/w/loose-b")]
    assert keys_of(get("/api/sessions", sort="started", order="asc", utc="true")) == started
    assert keys_of(get("/api/sessions", sort="started", utc="true")) == started[::-1]
    assert keys_of(get("/api/sessions", sort="active", utc="true"))[0] == ("claude", "dear")
    assert keys_of(get("/api/sessions", sort="project", order="asc", utc="true")) == [
        ("claude", "dear"), ("claude", "mid"), ("claude", "unpriced"), ("claude", "/w/loose-a"),
        ("claude", "/w/loose-b"), ("claude", "tie-a"), ("codex", "tie-a"), ("claude", "tie-b")]
    tokens = [row["tokens"] for row in get("/api/sessions", sort="tokens", order="asc")["rows"]]
    assert tokens == sorted(tokens)
    seen = []
    for skip in (0, 3, 6):
        body = get("/api/sessions", sort="started", order="asc", top="3", skip=str(skip), utc="true")
        assert body["count"] == 8
        seen += keys_of(body)
    assert seen == started
    for bad in ({"sort": "title"}, {"order": "up"}):
        status, _ = asyncio.run(ask(served(), "/api/sessions", bad))
        assert status == 400


def test_the_place_filters_take_several_one_to_a_line(many):
    def count(**query):
        return get("/api/sessions", utc="true", **query)["count"]

    assert count(folder="/w/tool") == 3 and count(folder="/w/loose-a") == 1
    assert count(folder="/w/tool\n/w/loose-a") == 4
    assert count(project="/w/tool\n/w/loose-a\n") == 4
    assert count(folder="\n") == count() == 8
    body = get("/api/daily", folder="/w/tool\n/w/app", utc="true")
    assert body["filters"] == [{"name": "folder", "value": "/w/tool, /w/app"}]


def test_a_file_with_no_session_id_is_a_row_with_a_null_id_and_no_context(many):
    body = get("/api/sessions", utc="true")
    loose = [row for row in body["rows"] if row["session_id"] is None]
    assert [(row["harness"], row["cwd"], row["requests"]) for row in loose] == [
        ("claude", "/w/loose-a", 1), ("claude", "/w/loose-b", 1)]
    assert all(row["context"] is None for row in loose)
    assert all(row["marks"] == [] and row["marks_reason"] is None for row in loose)
    assert not any("title" in row for row in body["rows"])
    # nothing reads such a row by an id: the report's own key for it finds no session
    assert get("/api/session", session="file:1")["context"] is None


@pytest.fixture
def windows(monkeypatch):
    """Four sessions: a window the harness reported, one only the model table knows, a
    model with none, and a newest request whose prompt size the harness did not report."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    t = at("2026-10-01T12:00")
    conn = store.open_index()
    try:
        source(conn, "/c/th1.jsonl", [
            request("t1", t, harness="codex", model="m-a", input_tokens=20_000),
            request("t2", t + 60, harness="codex", model="m-a", input_tokens=51_680,
                    context_window=258_400)],
            lane="codex", harness="codex", session_id="th1", rank=1)
        source(conn, "/p/s1.jsonl", [request("r1", t, input_tokens=30_000),
                                     request("r2", t + 600, input_tokens=40_000)],
               session_id="s1", cwd="/w/app")
        source(conn, "/p/s1/subagents/agent-a.jsonl", [request("a1", t + 900, input_tokens=7)],
               session_id="s1", kind="subagent", agent_id="a", cwd="/w/app")
        source(conn, "/p/s2.jsonl", [request("u1", t, model="mystery-9", input_tokens=1234)],
               session_id="s2")
        source(conn, "/p/s3.jsonl", [request("v1", t, input_tokens=500),
                                     request("v2", t + 60, input_tokens=sessions.UNKNOWN)],
               session_id="s3")
    finally:
        conn.close()


def bare(context):
    """A context without its resume cost, which the resume tests check."""
    return None if context is None else {k: v for k, v in context.items() if k != "resume"}


def test_a_sessions_context_is_its_main_files_newest_request_against_its_window(windows):
    body = get("/api/sessions", utc="true")
    found = {row["session_id"]: bare(row["context"]) for row in body["rows"]}
    assert found == {
        "th1": {"tokens": 51_680, "window": 258_400},     # the window the harness reported
        "s1": {"tokens": 40_000, "window": 200_000},      # the model table's; not the agent's
        "s2": {"tokens": 1234, "window": None},           # no window anywhere
        "s3": None,                                       # a prompt size nobody reported
    }
    # the newest request whatever the range and filters, on the rows sent only
    ranged = get("/api/sessions", utc="true", until="2026-09-30")
    assert ranged["rows"] == []
    one = get("/api/sessions", utc="true", model="m-a", top="1")
    assert len(one["rows"]) == 1 and one["rows"][0]["context"] is not None


def test_one_context_read_is_made_per_row_sent(windows, monkeypatch):
    asked = []
    real = reports.session_context

    def counted(conn, harness, session_id, **kwargs):
        asked.append((harness, session_id))
        return real(conn, harness, session_id, **kwargs)

    monkeypatch.setattr(reports, "session_context", counted)
    body = get("/api/sessions", utc="true", top="2", skip="1")
    assert sorted(asked) == sorted((row["harness"], row["session_id"])
                                   for row in body["rows"])
    assert len(asked) == 2 and body["count"] == 4


def test_one_session_carries_its_context_whatever_the_range(windows):
    assert bare(get("/api/session", session="s1", harness="claude")["context"]) == {
        "tokens": 40_000, "window": 200_000}
    assert bare(get("/api/session", session="th1")["context"]) == {
        "tokens": 51_680, "window": 258_400}
    before = get("/api/session", session="s1", until="2026-09-30")
    assert before["rows"] == [] and bare(before["context"]) == {"tokens": 40_000,
                                                                "window": 200_000}
    assert before["context"] == get("/api/session", session="s1")["context"]
    assert get("/api/session", session="s1", harness="codex")["context"] is None
    assert get("/api/session", session="nobody")["context"] is None
    assert get("/api/session", session="s3")["context"] is None


def test_a_session_sums_to_its_sessions_row_over_the_same_filters(seeded):
    for filters in ({}, {"since": "2026-10-02", "until": "2026-10-02"}, {"model": "m-a"}):
        rows = get("/api/sessions", utc="true", **filters)["rows"]
        for harness, sid in (("claude", "s1"), ("claude", "s2"), ("opencode", "ses_p")):
            one = get("/api/session", session=sid, harness=harness, utc="true", **filters)
            found = [row for row in rows if row["session_id"] == sid]
            if not found:
                assert one["rows"] == [] and one["total"]["requests"] == 0
                continue
            for name in SUM_KEYS - {"cost", "unknown", "harness_cost"}:
                assert one["total"][name] == found[0][name], (sid, filters, name)
            assert one["total"]["cost"] == pytest.approx(found[0]["cost"])


def test_a_session_is_split_by_agent_and_model(seeded):
    body = get("/api/session", session="s1", utc="true")
    assert [(r["agent"], r["kind"], r["model"]) for r in body["rows"]] == [
        ("main", "main", "m-a"), ("main", "main", "m-b"), ("a", "subagent", "m-a"),
        ("a", "subagent", "mystery-9"), ("b", "workflow", "m-b")]
    assert set(body["rows"][0]) == {"agent", "kind", "title", "model", "first_ts",
                                    "last_ts", *ROW_KEYS}
    assert body["rows"][0]["title"] == "Tidy the parser" and body["rows"][4]["title"] is None
    assert body["filters"] == [{"name": "session", "value": "s1"}]


def test_a_cloud_copys_session_says_its_figures_are_a_lower_bound(seeded):
    """`lower_bound` holds what sessions says the copy lacks; a local session's is
    empty."""
    assert get("/api/session", session="s1", utc="true")["lower_bound"] == []
    sessions.cloud.cloud_add("session_0123456789abcdefABCDEF", source="hand")
    sid = sessions.cloud.store_id("session_0123456789abcdefABCDEF")
    t = ClaudeTranscript(sessions.cloud.store_root(), session_id=sid,
                         project=sessions.cloud.STORE_PROJECT, cwd="/w/copy")
    t.user("go")
    t.assistant("done", usage=usage(output=5), request_id="req_cloud_copy")
    t.write()
    index.pass_(projects=None, readings=SimpleNamespace(prune=lambda **kw: 0), workers=1)
    body = get("/api/session", session=sid, harness="claude", utc="true")
    assert body["rows"] and body["lower_bound"] == sessions.cloud.lacks_of(sid)
    assert body["lower_bound"][-1] == sessions.cloud.NO_SUBAGENTS
    assert get("/api/session", session="s1", utc="true")["lower_bound"] == []


def test_projects_send_a_key_or_a_cwd(seeded):
    body = get("/api/projects", utc="true")
    assert {(row["project"], row["cwd"]) for row in body["rows"]} == {
        (None, "/w/app"), (None, "/w/oc")}
    assert set(body["rows"][0]) == {"project", "cwd", "models", *ROW_KEYS}
    assert body["by"] == "project"


@pytest.fixture
def keyed(monkeypatch):
    """An index holding project keys an earlier pass stored: two folders under one key, a
    third folder under another key, and a folder with none."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    t = at("2026-10-01T12:00")
    conn = store.open_index()
    try:
        source(conn, "/p/a.jsonl", [request("r1", t)], session_id="s1", cwd="/w/app",
               project="key-app")
        source(conn, "/p/b.jsonl", [request("r2", t + 60), request("r3", t + 120)],
               session_id="s2", cwd="/w/app-wt", project="key-app")
        source(conn, "/p/c.jsonl", [request("r4", t + 180, model="m-b")], session_id="s3",
               cwd="/w/tool", project="key-tool")
        source(conn, "/c/d.jsonl", [request("t1", t + 240, harness="codex", model="gpt-x")],
               lane="codex", harness="codex", session_id="s4", cwd="/w/app", rank=1)
    finally:
        conn.close()


def test_projects_by_dir_group_by_cwd_alone_over_stored_keys(keyed):
    by_key = get("/api/projects", utc="true")
    assert {(r["project"], r["cwd"], r["requests"]) for r in by_key["rows"]} == {
        ("key-app", None, 3), ("key-tool", None, 1), (None, "/w/app", 1)}
    body = get("/api/projects", by="folder", utc="true")
    assert body["by"] == "folder"
    assert {(r["project"], r["cwd"], r["requests"]) for r in body["rows"]} == {
        (None, "/w/app", 2), (None, "/w/app-wt", 2), (None, "/w/tool", 1)}
    assert set(body["rows"][0]) == {"project", "cwd", "models", *ROW_KEYS}
    assert body["total"] == by_key["total"]
    app = next(row for row in body["rows"] if row["cwd"] == "/w/app")
    assert app["models"] == ["gpt-x", "m-a"]
    status, _ = asyncio.run(ask(served(), "/api/projects", {"by": "session"}))
    assert status == 400


def test_the_dir_filter_matches_a_cwd_whatever_key_its_file_carries(keyed):
    def count(path, **query):
        return get(path, utc="true", **query)["total"]["requests"]

    assert count("/api/daily", folder="/w/app") == 2      # one keyed file, one with none
    assert count("/api/daily", project="/w/app") == 1     # the project filter: unkeyed only
    assert count("/api/daily", folder="/w/app-wt") == 2
    assert count("/api/daily", folder="/w/app/") == 2     # a slash after it changes nothing
    assert count("/api/daily", folder="/w/gone") == 0
    assert count("/api/daily", folder="/w/app", harness="codex") == 1
    assert count("/api/daily", folder="/w/app", project="key-app") == 1
    assert count("/api/daily", folder="") == 5            # an empty one filters nothing
    for path, query in (("/api/daily", {"by": "month"}), ("/api/sessions", {}),
                        ("/api/projects", {}), ("/api/projects", {"by": "folder"}),
                        ("/api/models", {}), ("/api/terms", {}),
                        ("/api/terms", {"by": "day"})):
        body = get(path, utc="true", folder="/w/tool", **query)
        assert body["total"]["requests"] == 1, path
        assert body["filters"] == [{"name": "folder", "value": "/w/tool"}], path
    assert [row["session_id"] for row in get("/api/sessions", folder="/w/app")["rows"]] == [
        "s1", "s4"]
    assert count("/api/session", session="s1", folder="/w/app") == 1
    assert count("/api/session", session="s1", folder="/w/tool") == 0
    assert count("/api/terms", by="agent", session="s2", folder="/w/app-wt") == 2
    assert count("/api/requests", session="s2", folder="/w/app-wt") == 2
    assert count("/api/requests", session="s2", folder="/w/app") == 0
    assert "whole path" in refused("/api/daily", folder="app")


def test_projects_send_the_home_dir_in_both_groupings(keyed, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_home", lambda: "/home/alice")
    assert get("/api/projects")["home"] == "/home/alice"
    assert get("/api/projects", by="folder")["home"] == "/home/alice"
    monkeypatch.setattr(pagehandlers, "_home", lambda: None)
    assert get("/api/projects")["home"] is None


def test_the_home_dir_is_the_accounts_or_none_when_it_cannot_be_said(monkeypatch):
    assert pagehandlers._home() == str(Path.home())

    def lost():
        raise RuntimeError("no home")

    monkeypatch.setattr(Path, "home", lost)
    assert pagehandlers._home() is None


def test_every_report_the_status_and_the_limits_carry_the_servers_date(seeded, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 3))
    for path, query in (*READS, ("/api/projects", {"by": "folder"}),
                        ("/api/daily", {"utc": "true"}), ("/api/limits", {})):
        assert get(path, **query)["today"] == "2026-10-03", path
    assert pagehandlers.gather_limits()["today"] == "2026-10-03"


def test_models_send_the_price_provenance_without_its_source(seeded):
    body = get("/api/models", utc="true")
    by_model = {row["model"]: row for row in body["rows"]}
    assert set(by_model) == {"m-a", "m-b", "mystery-9"}
    [found] = by_model["m-a"]["provenance"]
    assert set(found) == set(page.PROVENANCE.items)
    assert (found["rule"], found["period"]) == ("exact", None)
    direct = reports.report("models", fresh=False).as_dict()
    assert "source" in direct["rows"][0]["provenance"][0]


def test_cost_sends_today_and_the_six_days_before_it(seeded, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 3))
    body = get("/api/cost")
    assert body["today"] == "2026-10-03" and body["tz"] == times.read().zone_name
    local = dt.datetime(2026, 9, 27).astimezone().timestamp()
    assert body["since"] == local and body["until"] is None
    expected = reports.report("daily", since="2026-09-27", fresh=False)
    assert body["total"]["requests"] == expected.total["requests"]
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 20))
    assert get("/api/cost")["rows"] == []


def test_status_cuts_the_lane_facts_and_held_reasons_to_declared_lists(seeded):
    lanes = {"claude": {"harness": "claude", "rank": 0, "root": "/h/claude", "state": "online",
                        "reason": None, "listed": 4, "held": 0, "compressed": 0,
                        "checked_at": LAST_PASS, "unreadable": [["/h/claude/x", "denied"]]},
             "codex": {"harness": "codex", "rank": 1, "root": "/h/codex", "state": "offline",
                       "reason": "root not found", "listed": 0, "held": 0,
                       "compressed": 0, "checked_at": LAST_PASS, "unreadable": [],
                       "imports_path": "/h/codex/imports.json",
                       "imports_reason": "imports file not found", "imported": 0,
                       "originator_only": 0, "a_new_fact": {"open": 1}}}
    conn = store.connect()
    try:
        with moxi.store.transaction(conn):
            store.set_meta(conn, store.META_LANES, json.dumps(lanes))
    finally:
        conn.close()
    conn = store.connect()
    try:
        source(conn, "/p/held.jsonl", [request("h1", at("2026-10-01T09:00"))],
               session_id="held", held="the source is gone")
    finally:
        conn.close()
    body = get("/api/status")
    assert body["harness_names"]["grok"] == "Grok Build"
    assert body["harness_names"]["pi"] == "Pi"
    assert set(body["harness_names"]) == set(page.HARNESSES)
    by_lane = {lane["lane"]: lane for lane in body["lanes"]}
    assert set(by_lane) == {"claude", "codex", "opencode"}
    claude, codex = by_lane["claude"], by_lane["codex"]
    assert set(claude) == set(page.LANE.items)
    assert claude["unreadable"] == [{"path": "/h/claude/x", "reason": "denied"}]
    assert claude["held_reasons"] == [{"name": "the source is gone", "value": 1}]
    assert (claude["held"], claude["files"]) == (1, 5)
    assert (codex["state"], codex["reason"], codex["imports_path"]) == (
        "offline", "root not found", "/h/codex/imports.json")
    assert by_lane["opencode"]["state"] is None and by_lane["opencode"]["root"] is None
    total = body["total"]
    assert total["last_pass"] == LAST_PASS and total["index_version"] == store.INDEX_VERSION
    assert total["held_rows"] == [{"lane": "claude", "path": "/p/held.jsonl", "part": "",
                                   "reason": "the source is gone"}]
    assert body["index"]["last_pass"] == LAST_PASS


# --- the cost terms, the requests and the rates ----------------------------------------------

def test_terms_by_model_send_each_group_with_its_terms_and_agree_with_models(seeded):
    body = get("/api/terms", utc="true")
    assert body["by"] == "model"
    models_ = {row["model"]: row for row in get("/api/models", utc="true")["rows"]}
    assert {row["model"] for row in body["rows"]} == set(models_)
    for row in body["rows"]:
        assert set(row) == set(page.TERMS_ROW)
        assert (row["period"], row["agent"], row["kind"]) == (None, None, None)
        assert row["tokens"] == models_[row["model"]]["tokens"]
        if row["cost"] is None:
            assert models_[row["model"]]["cost"] is None and row["split"] == []
            continue
        assert row["cost"] == pytest.approx(models_[row["model"]]["cost"])
        assert sum(g["cost"] for g in row["groups"] if g["cost"] is not None) == pytest.approx(
            row["cost"])
        assert sum(item["cost"] for item in row["split"]) == pytest.approx(row["cost"])
        for group in row["groups"]:
            assert set(group) == set(page.GROUP.items)
            assert [t["class"] for t in group["terms"]] == [
                "input", "cache_read", "cache_write_5m", "cache_write_1h", "output"]
            assert sum(t["cost"] for t in group["terms"]) == pytest.approx(group["cost"])
    [mystery] = [row for row in body["rows"] if row["model"] == "mystery-9"]
    [group] = mystery["groups"]
    assert group["cost"] is None and group["why"]
    assert all(t["cost"] is None and "cost" in t["unknown"] for t in group["terms"])
    assert body["total"]["split"] and set(body["total"]) == {*page.SUMS, "split", "saving"}


def test_the_terms_total_carries_what_caching_saved_or_null(seeded):
    whole = get("/api/terms", utc="true")
    # the seeded index holds an unknown model with no cache tokens, which hides nothing
    assert whole["unpriced_models"]
    for body in (whole, get("/api/terms", by="day", utc="true"),
                 get("/api/terms", by="month", utc="true")):
        saving = body["total"]["saving"]
        assert set(saving) == set(page.SAVING.items)
        assert saving == pytest.approx(whole["total"]["saving"])
        assert (saving["input_tokens"], saving["read_tokens"]) == (
            body["total"]["input"], body["total"]["cache_read"])
        assert saving["read_tokens"] > 0
        assert saving["reads_cost"] == pytest.approx(sum(
            item["cost"] for item in body["total"]["split"] if item["class"] == "cache_read"))
        assert saving["saved"] == pytest.approx(
            saving["reads_at_input"] - saving["reads_cost"] - saving["write_extra"])
    one_session = get("/api/terms", by="agent", session="s1", harness="claude", utc="true")
    assert one_session["total"]["saving"]["read_tokens"] == one_session["total"]["cache_read"]
    # a range with no cache read
    assert get("/api/terms", utc="true", since="2031-01-01")["total"]["saving"] is None


def test_the_terms_total_has_no_saving_with_no_index():
    body = get("/api/terms", utc="true")
    assert body["rows"] == [] and body["total"]["saving"] is None


def test_the_terms_total_has_no_saving_where_a_cached_group_is_unpriced(seeded):
    conn = store.open_index()
    try:
        source(conn, "/p/cached.jsonl", [request("u1", at("2026-10-01T12:00"), model="half",
                                                 cache_read=200)], session_id="s-half")
    finally:
        conn.close()
    body = get("/api/terms", utc="true")
    assert body["total"]["cache_read"] > 200 and body["total"]["saving"] is None
    assert get("/api/terms", utc="true", model="m-b")["total"]["saving"] is not None


def test_terms_by_day_and_by_a_sessions_agent(seeded):
    days = get("/api/terms", by="day", utc="true")
    assert days["by"] == "day"
    daily = get("/api/daily", utc="true")["rows"]
    assert [row["period"] for row in days["rows"]] == sorted({row["period"] for row in daily})
    for row in days["rows"]:
        mine = [d for d in daily if d["period"] == row["period"]]
        assert row["tokens"] == sum(d["tokens"] for d in mine)
        assert sum(item["cost"] for item in row["split"]) == pytest.approx(row["cost"])
    agents = get("/api/terms", by="agent", session="s1", harness="claude", utc="true")
    assert [(row["agent"], row["kind"]) for row in agents["rows"]] == [
        ("main", "main"), ("a", "subagent"), ("b", "workflow")]
    assert {"name": "session", "value": "s1"} in agents["filters"]
    assert "needs a session id" in refused("/api/terms", by="agent")
    narrowed = get("/api/terms", session="s1", harness="claude", utc="true")
    assert narrowed["total"]["requests"] == get(
        "/api/session", session="s1", harness="claude", utc="true")["total"]["requests"]


@pytest.fixture
def requests_seeded(monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        requests_index(conn)
    finally:
        conn.close()


def test_requests_send_one_row_per_request_with_the_marks_between_them(requests_seeded):
    body = get("/api/requests", session="s1", harness="claude", utc="true")
    rows = body["rows"]
    assert [row["n"] for row in rows] == [1, 2, 3, 4]
    assert set(rows[0]) == set(page.REQUEST_ROW)
    assert [row["turn_start"] for row in rows] == [False, False, True, False]
    assert rows[1]["tier"] == "fast"
    assert "output" in rows[2]["unknown"]
    assert rows[0]["window"] == 200000 and rows[3]["window"] is None
    assert "window" in rows[3]["unknown"]
    for row in rows:
        assert sum(item["cost"] for item in row["split"]) == pytest.approx(row["cost"])
    total = body["total"]
    assert total["marks"] == [{"after": 2, "ts": at("2026-10-01T12:00") + 90,
                               "trigger": "auto", "pre_tokens": 167_412}]
    assert (total["turns"], total["claimed_elsewhere"], total["copied_marks"],
            total["marks_known"]) == (2, 0, 0, True)
    sub = get("/api/requests", session="s1", agent="a", harness="claude", utc="true")
    assert [row["model"] for row in sub["rows"]] == ["m-b", "m-b"]
    assert sub["total"]["turns"] is None and sub["total"]["marks"] == []
    resumed = get("/api/requests", session="s2", harness="claude", utc="true")
    assert resumed["total"]["claimed_elsewhere"] == 3 and resumed["total"]["copied_marks"] == 1


def test_sessions_carry_their_turns_and_subagent_share_and_sort_by_both(requests_seeded):
    rows = {row["session_id"]: row for row in get("/api/sessions", utc="true")["rows"]}
    assert rows["s1"].keys() == page.SESSION_ROW.keys()
    assert (rows["s1"]["turns"], rows["s2"]["turns"]) == (2, 3)
    agent = [row for row in get("/api/session", session="s1", harness="claude", utc="true")["rows"]
             if row["agent"] == "a"]
    share = sum(row["cost"] for row in agent) / rows["s1"]["cost"]
    assert rows["s1"]["subagent_share"] == pytest.approx(share) and 0 < share < 1
    assert rows["s2"]["subagent_share"] == 0.0

    def order(**query):
        return [row["session_id"] for row in get("/api/sessions", utc="true", **query)["rows"]]

    assert order(sort="turns") == ["s2", "s1"]
    assert order(sort="turns", order="asc") == ["s1", "s2"]
    assert order(sort="subagent_share") == ["s1", "s2"]
    assert order(sort="subagent_share", order="asc") == ["s2", "s1"]


def test_requests_need_a_session_and_answer_empty_for_an_unknown_one(requests_seeded):
    status, _body = asyncio.run(ask(served(), "/api/requests", {}))
    assert status == 400
    body = get("/api/requests", session="nope")
    assert body["rows"] == [] and body["total"]["marks"] == []


#: A dated `[[model]]` row over the reports' test table's `m-a`.
DATED = models.Override(id="m-a", prices={"input": 4.0, "output": 20.0},
                        start=at("2026-01-01T00:00"), note="the new rate", number=1)


@pytest.fixture
def rates(monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table(DATED))


def test_prices_send_the_models_asked_for_cut_to_their_shape(rates):
    body = get("/api/prices", models="m-a,gpt-x,mystery-9")
    assert set(body) == set(page.PRICES)
    assert body["matched"] == 0 and body["rows"] == 4
    by_model = {row["model"]: row for row in body["models"]}
    assert list(by_model) == ["m-a", "gpt-x", "mystery-9"]
    m_a = by_model["m-a"]
    assert set(m_a) == set(page.RATE.items)
    assert (m_a["input"], m_a["output"]) == (4.0, 20.0)
    assert m_a["provenance"]["period"] == {"from": "2026-01-01", "to": None}
    assert m_a["provenance"]["layer"] == "override"
    gpt = by_model["gpt-x"]
    [priority] = gpt["tiers"]
    assert priority["name"] == "priority"
    assert priority["conditions"] == {"above_tokens": None, "service_tier": "priority",
                                      "speed": None}
    assert priority["prices"]["cache_read"] == 0.2 and priority["prices"]["input"] == 2.0
    mystery = by_model["mystery-9"]
    assert mystery["input"] is None and mystery["tiers"] == []
    assert {"input", "output", "window", "tiers", "provider"} <= set(mystery["unknown"])
    [row] = body["overrides"]
    assert (row["id"], row["prices"]["input"], row["note"]) == ("m-a", 4.0, "the new rate")
    assert row["from"].startswith("2026-01-01") and row["to"] is None
    assert [layer["layer"] for layer in body["layers"]] == ["shipped", "override"]


def test_prices_look_each_model_up_under_its_provider(monkeypatch):
    seeded = models.Table(doc({"acme/zz-1": {"input": 1.0, "output": 2.0, "provider": "acme"}}))
    monkeypatch.setattr(models, "table", lambda *a, **k: seeded)
    body = get("/api/prices", models="zz-1,zz-1", providers=",acme")
    assert [row["asked_provider"] for row in body["models"]] == [None, "acme"]
    assert [row["input"] for row in body["models"]] == [None, 1.0]
    assert body["models"][1]["provenance"]["rule"] == "provider prefix"
    assert "one for each id" in refused("/api/prices", models="m-a", providers="a,b")
    assert "go with models" in refused("/api/prices", providers="anthropic")


def test_prices_search_the_table_and_say_how_many_matched(rates):
    body = get("/api/prices", q="M-")
    assert [row["model"] for row in body["models"]] == ["m-a", "m-b"]
    assert body["matched"] == 2
    none = get("/api/prices")
    assert none["models"] == [] and none["matched"] == 0 and none["overrides"]
    assert "2 characters" in refused("/api/prices", q="m")


def test_prices_refuse_both_keys_and_more_than_a_hundred_ids(rates):
    assert "not both" in refused("/api/prices", models="m-a", q="m-")
    many = ",".join(f"m-{n}" for n in range(pagehandlers.PRICES_MAX + 1))
    assert "at most 100" in refused("/api/prices", models=many)
    assert len(get("/api/prices", models=",".join(["m-a"] * 100))["models"]) == 100


def test_prices_search_the_shipped_table_past_fifty_matches():
    body = get("/api/prices", q="claude")
    assert len(body["models"]) == pagehandlers.MATCHES_MAX < body["matched"]
    ids = [row["model"] for row in body["models"]]
    assert ids == sorted(ids)


# --- the declared shapes on an index that isn't there or isn't this usage's -----------------

READS = [("/api/daily", {}), ("/api/daily", {"by": "month"}), ("/api/sessions", {}),
         ("/api/session", {"session": "s1"}), ("/api/projects", {}), ("/api/models", {}),
         ("/api/terms", {}), ("/api/terms", {"by": "agent", "session": "s1"}),
         ("/api/requests", {"session": "s1"}), ("/api/status", {}), ("/api/cost", {})]


def test_every_read_holds_its_shape_with_no_index():
    assert not store.index_path().exists()
    for path, query in READS:
        body = get(path, **query)
        assert "run `moxi usage index` to build it" in body["index"]["note"], path
        assert body.get("rows", body.get("lanes")) == [], path
    assert get("/api/status")["total"]["index_version"] == 0
    assert not store.index_path().exists()


def _set_version(version: int) -> None:
    store.open_index().close()
    conn = sqlite3.connect(store.index_path())
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def test_every_read_holds_its_shape_on_an_older_index_and_migrates_nothing():
    _set_version(store.INDEX_VERSION - 1)
    for path, query in READS:
        body = get(path, **query)
        assert "run `moxi usage index` to bring it up" in body["index"]["note"], path
    assert get("/api/status")["total"]["index_version"] == store.INDEX_VERSION - 1
    conn = sqlite3.connect(store.index_path())
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == store.INDEX_VERSION - 1
    finally:
        conn.close()


def test_an_index_from_a_newer_usage_is_a_422_with_its_text():
    _set_version(store.INDEX_VERSION + 1)
    for path, query in READS:
        text = refused(path, **query)
        assert f"newer than the {store.INDEX_VERSION} this version knows" in text, path


# --- the restart point ------------------------------------------------------------------------

PARENT = "0190d000-0000-7000-8000-00000000f0a1"
FORK = "0190d000-0000-7000-8000-00000000f0a2"
HELPER = "a0190d00000000f0"


@pytest.fixture
def priced_point(monkeypatch):
    """The model table the live restart point's tests price their calls with."""
    monkeypatch.setattr(models, "table", lambda *a, **k: point_table())


def call(t, tokens, *, read, request_id, write=0, write_1h=0, carried=False):
    """One prompt and the request answering it, `tokens` its whole prompt."""
    t.user("go")
    request = t.request(usage_block=usage(
        input_tokens=tokens - read - write, cache_read=read,
        cache_write=write, cache_write_1h=write_1h), model=POINT_MODEL,
        request_id=request_id)
    fields = ({"forkedFrom": {"sessionId": PARENT, "messageUuid": request_id}}
              if carried else {})
    request.text("ok", **fields)


#: The parent's calls, as (context, read): a warm start, then steady growth.
PARENT_CALLS = [(30_000, 12_000), (34_000, 29_000), (37_000, 33_000), (40_000, 36_000)] + [
    (40_000 + 2_000 * n, 38_000 + 2_000 * n) for n in range(1, 11)]


def parent_and_fork():
    """A parent session and a fork of it that carries the parent's first six requests,
    then a synthetic line, a sidechain request and three calls of its own. The parent is
    the larger file, so the requests the two share are counted (`won`) under it."""
    root = Path(sessions.root("claude"))
    parent = ClaudeTranscript(root, session_id=PARENT)
    fork = ClaudeTranscript(root, session_id=FORK)
    for n, (tokens, read) in enumerate(PARENT_CALLS):
        write = 1_000 if n == 0 else 0
        call(parent, tokens, read=read, request_id=f"req_p{n}", write=write,
             write_1h=write)
        if n < 6:
            call(fork, tokens, read=read, request_id=f"req_p{n}", write=write,
                 write_1h=write, carried=True)
    fork.synthetic()
    aside = fork.request(request_id="req_aside", model=POINT_MODEL,
                         usage_block=usage(input_tokens=5_000, cache_read=0))
    aside.text("aside", isSidechain=True)
    for n, tokens in enumerate((60_000, 70_000, 75_000)):
        call(fork, tokens, read=tokens - 4_000, request_id=f"req_f{n}")
    helper = parent.subagent(HELPER)
    for n, tokens in enumerate((20_000, 22_000, 23_000, 24_000, 30_000)):
        call(helper, tokens, read=tokens - 1_000, request_id=f"req_h{n}")
    parent.write()
    fork.write()
    index.pass_(projects=None, workers=1)


def answer_of(found):
    """What `/api/restart-point` answers for a `SessionPoint` the transcript gives."""
    point = found.point
    return {"harness": found.harness, "session": found.session_id, "model": point.model,
            "marks": [{"mark": name, "tokens": mark.tokens, "reason": mark.reason}
                      for name, mark in point.marks.items()],
            "reason": point.reason}


def test_a_forks_restart_point_from_the_index_is_the_one_its_transcript_gives(
        priced_point):
    parent_and_fork()
    conn = store.connect(create=False)
    try:
        won = dict(conn.execute(
            "SELECT r.won, COUNT(*) FROM requests r JOIN files f ON f.id = r.file_id"
            " WHERE f.session_id = ? AND r.synthetic = 0 GROUP BY 1", (FORK,)).fetchall())
    finally:
        conn.close()
    assert won == {0: 6, 1: 4}, "the fork's carried requests are counted under the parent"
    body = get("/api/restart-point", harness="claude", session=FORK)
    found = usage_api.session_restart_point(FORK, harness="claude")
    assert found.point.calls == 3 and found.point.available
    assert body == answer_of(found)
    assert body["model"] == POINT_MODEL and body["reason"] is None
    one, half, two = (mark["tokens"] for mark in body["marks"])
    assert 0 < one < half < two
    # the parent and its agent read the same way
    assert (get("/api/restart-point", harness="claude", session=PARENT)
            == answer_of(usage_api.session_restart_point(PARENT, harness="claude")))
    agent = get("/api/restart-point", harness="claude", session=PARENT, agent=HELPER)
    assert agent == answer_of(usage_api.session_restart_point(
        PARENT, agent_id=HELPER, harness="claude"))
    assert agent != get("/api/restart-point", harness="claude", session=PARENT,
                        agent="main")


def test_the_index_read_folds_a_shared_request_once_and_keeps_the_write_split():
    conn = store.open_index()
    t = at("2026-10-01T12:00")
    copy = [request("r1", t, model="m-a", input_tokens=30_000, cache_read=10_000,
                    cache_write=3_000, cache_write_1h=1_000),
            request("r2", t + 60, input_tokens=32_000, cache_read=sessions.UNKNOWN,
                    cache_write=sessions.UNKNOWN, cache_write_1h=sessions.UNKNOWN)]
    source(conn, "/a/s9.jsonl", copy, lane="archive:a", rank=3, session_id="s9")
    source(conn, "/p/s9.jsonl", [*copy, request("r3", t + 120, input_tokens=0),
                                 request("r4", t + 180, input_tokens=33_000,
                                         sidechain=True)],
           session_id="s9")
    conn.close()
    calls = reports.reader_calls("claude", "s9")
    assert calls == [thresholds.Call(30_000, 10_000, 2_000, 1_000, "m-a"),
                     thresholds.Call(32_000, None, None, None, "m-a")]
    assert reports.reader_calls("codex", "s9") is None
    assert reports.reader_calls("claude", "s9", agent="nobody") is None


def test_the_restart_point_says_why_there_is_none(priced_point):
    no_index = get("/api/restart-point", harness="claude", session=PARENT)
    assert no_index == {
        "harness": "claude", "session": PARENT, "model": None,
        "marks": [{"mark": name, "tokens": None, "reason": pagehandlers.NO_READER}
                  for name in ("1x", "1.5x", "2x")],
        "reason": pagehandlers.NO_READER}
    parent_and_fork()
    assert get("/api/restart-point", harness="codex",
               session=PARENT)["reason"] == pagehandlers.NO_READER
    assert get("/api/restart-point", harness="claude", session=PARENT,
               agent="nobody")["reason"] == pagehandlers.NO_READER
    # a model the table cannot price: every mark says why
    unpriced = ClaudeTranscript(Path(sessions.root("claude")), session_id=FORK[:-2] + "ff")
    unpriced.user("go")
    unpriced.assistant("ok", usage=usage(input_tokens=1_000, cache_read=20_000),
                       model="claude-unpriced-1")
    unpriced.write()
    index.pass_(projects=None, workers=1)
    body = get("/api/restart-point", harness="claude", session=unpriced.session_id)
    assert body["model"] == "claude-unpriced-1" and body["reason"]
    assert {mark["reason"] for mark in body["marks"]} == {body["reason"]}
    assert all(mark["tokens"] is None for mark in body["marks"])


def test_each_session_row_sent_carries_the_marks_its_restart_point_gives(priced_point):
    parent_and_fork()
    body = get("/api/sessions", utc="true")
    rows = {row["session_id"]: row for row in body["rows"]}
    for sid in (PARENT, FORK):
        point = get("/api/restart-point", harness="claude", session=sid)
        assert rows[sid]["marks"] == [{"mark": mark["mark"], "tokens": mark["tokens"]}
                                      for mark in point["marks"]]
        assert [mark["mark"] for mark in rows[sid]["marks"]] == ["1x", "1.5x", "2x"]
        assert rows[sid]["marks_reason"] is None
        # one session's answer carries the marks its row does, whatever the range
        one = get("/api/session", session=sid, harness="claude", until="2000-01-01")
        assert (one["marks"], one["marks_reason"]) == (rows[sid]["marks"], None)
        assert get("/api/session", session=sid)["marks"] == rows[sid]["marks"]


def test_a_session_whose_point_gives_no_marks_carries_none_and_why(priced_point):
    parent_and_fork()
    unpriced = ClaudeTranscript(Path(sessions.root("claude")), session_id=FORK[:-2] + "ff")
    unpriced.user("go")
    unpriced.assistant("ok", usage=usage(input_tokens=1_000, cache_read=20_000),
                       model="claude-unpriced-1")
    unpriced.write()
    index.pass_(projects=None, workers=1)
    row = next(row for row in get("/api/sessions", utc="true")["rows"]
               if row["session_id"] == unpriced.session_id)
    point = get("/api/restart-point", harness="claude", session=unpriced.session_id)
    assert row["marks"] == [] and row["marks_reason"] == point["reason"]
    assert row["marks_reason"]
    one = get("/api/session", session=unpriced.session_id, harness="claude")
    assert (one["marks"], one["marks_reason"]) == ([], point["reason"])
    # a session the index doesn't hold under the harness asked
    assert get("/api/session", session=PARENT, harness="codex")["marks_reason"] == (
        pagehandlers.NO_READER)
    # no harness holds a session of that id: no marks and no reason
    nobody = get("/api/session", session="nobody")
    assert (nobody["marks"], nobody["marks_reason"]) == ([], None)


def test_one_marks_read_is_made_per_row_sent(priced_point, monkeypatch):
    parent_and_fork()
    asked = []
    real = reports._file_calls

    def counted(conn, files, agent):
        asked.append((list(files), agent))
        return real(conn, files, agent)

    monkeypatch.setattr(reports, "_file_calls", counted)
    body = get("/api/sessions", utc="true", top="1", skip="1")
    assert len(body["rows"]) == 1 and body["count"] == 2
    assert len(asked) == 1 and asked[0][1] == "main"
    asked.clear()
    get("/api/sessions", utc="true", sort="context", top="1")
    assert len(asked) == 1, "the context sort reads every context but only the marks sent"


def test_the_files_table_is_read_once_for_every_row_sents_marks(priced_point, monkeypatch):
    # Finding a session's main file works its session and agent out per file, so each
    # read scans the files table; a page of 500 rows reads it once, not 500 times.
    parent_and_fork()
    asked = []
    real = reports._reader_files

    def counted(conn, keys, agent):
        keys = list(keys)
        asked.append((sorted(keys), agent))
        return real(conn, keys, agent)

    monkeypatch.setattr(reports, "_reader_files", counted)
    body = get("/api/sessions", utc="true")
    assert len(body["rows"]) == 2 and all(row["marks"] for row in body["rows"])
    assert asked == [(sorted(("claude", row["session_id"]) for row in body["rows"]), "main")]


def test_the_restart_point_needs_a_harness_and_a_session():
    for query in ({}, {"harness": "claude"}, {"session": PARENT},
                  {"harness": "nobody", "session": PARENT}):
        status, _ = asyncio.run(ask(served(), "/api/restart-point", query))
        assert status == 400, query


# --- limits ---------------------------------------------------------------------------------

def put_readings(*found: Reading) -> None:
    conn = readings.open_store()
    try:
        readings.store(conn, found, now=time.time(), days=7)
    finally:
        conn.close()


def codex_reading(used: float, *, observed: float | None = None, extra: dict | None = None,
                  minutes: int = 300) -> Reading:
    now = time.time()
    observed = now - 60 if observed is None else observed
    return Reading("codex", "codex", minutes, "primary", used, now + 3600, observed,
                   "rollout", "thread-1", "pro", json.dumps(extra) if extra else None)


def test_limits_sends_each_window_with_its_dollars_as_a_list():
    put_readings(codex_reading(42.0, extra={"usedDollars": 3.5, "credits": {"limit_usd": 20,
                                                                            "plan": "x"}}))
    before = time.time()
    body = get("/api/limits")
    assert before <= body["now"] <= time.time()
    assert set(body) == {"now", "today", "rows", "pull", "notes"}
    windows = {(r["harness"], r["label"]): r for r in body["rows"]}
    five = windows[("codex", "5h")]
    assert set(five) == set(page.WINDOW.items)
    assert (five["state"], five["used_percent"], five["plan_type"]) == ("fresh", 42.0, "pro")
    assert five["dollars"] == [{"name": "usedDollars", "value": 3.5},
                               {"name": "credits limit_usd", "value": 20.0}]
    assert five["observed_at"].endswith("Z") and five["unknown"] == []
    assert (five["usage_account_id"], five["usage_account_name"]) == ("codex", "Codex")
    seven = windows[("codex", "7d")]
    assert seven["state"] == "unavailable" and seven["used_percent"] is None
    assert "used_percent" in seven["unknown"] and "age_s" not in seven["unknown"]
    assert windows[("claude", "5h")]["state"] == "unavailable"


def test_limits_name_the_account_of_each_row(tmp_path):
    homes = {ident: tmp_path / ident for ident in ("one", "two")}
    write_config(
        f'[[usage_account]]\nid = "one"\nname = "One"\nharness = "codex"\n'
        f'home = {json.dumps(str(homes["one"]))}\ndefault = true\n'
        f'[[usage_account]]\nid = "two"\nname = "Two"\nharness = "codex"\n'
        f'home = {json.dumps(str(homes["two"]))}\n')
    now = time.time()
    put_readings(*(Reading("codex", "codex", 300, "primary", used, now + 3600, now - 60,
                           "rollout", source_root=str(homes[ident] / "sessions"),
                           usage_account_id=ident)
                   for ident, used in (("one", 10.0), ("two", 80.0))))
    body = get("/api/limits")
    five = {(r["usage_account_id"], r["usage_account_name"]): r["used_percent"]
            for r in body["rows"] if (r["harness"], r["label"]) == ("codex", "5h")}
    assert five == {("one", "One"): 10.0, ("two", "Two"): 80.0}
    assert all(set(row) == set(page.WINDOW.items) for row in body["rows"])


def test_limits_carries_stored_signin_state_on_window_rows(tmp_path, monkeypatch):
    import subprocess
    import moxi.config
    from moxi_usage import signin

    moxi.config.set_value("moxi", "accounts", [
        {"id": "main", "harness": "claude", "name": "Main", "home": "default", "default": True},
    ], by="test")
    before = [row for row in get("/api/limits")["rows"] if row["usage_account_id"] == "main"]
    assert before and all(row["signin_state"] is None for row in before)

    monkeypatch.setattr("moxi.harnesses.binary", lambda *args, **kwargs: "/bin/claude")
    monkeypatch.setattr(
        signin.proc, "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 1, stdout=b'{"loggedIn": false}', stderr=b""))
    signin.refresh_all(now=time.time(), force=True)

    after = [row for row in get("/api/limits")["rows"] if row["usage_account_id"] == "main"]
    assert after and all(row["signin_state"] == "signed-out" for row in after)


def test_limits_carry_when_each_window_opened():
    now = time.time()
    put_readings(Reading("codex", "codex", 300, "primary", 42.0, now + 3600, now - 60,
                         "rollout", "thread-1"),
                 Reading("codex", "codex", 10080, "secondary", 0.0, now + 7 * 86400,
                         now - 60, "rollout", "thread-1"))
    windows = {(r["harness"], r["label"]): r for r in get("/api/limits")["rows"]}
    assert windows[("codex", "5h")]["opened"] == limits.iso(now + 3600 - 300 * 60)
    assert windows[("codex", "7d")]["opened"] is None      # one reading that shows no use
    assert windows[("claude", "5h")]["opened"] is None
    assert "opened" not in windows[("claude", "5h")]["unknown"]


@pytest.fixture
def pulls(monkeypatch):
    """A pull through turns that brings nothing, and counts each time it is asked."""
    asked = []

    def pull(*, timeout_s):
        asked.append(timeout_s)
        return None

    monkeypatch.setattr(limits, "_puller", lambda: (pull, None))
    return asked


def test_the_limits_route_makes_no_pull_and_the_poller_does(pulls, monkeypatch):
    monkeypatch.setattr(pagehandlers, "PERIOD", 3600.0)
    put_readings(codex_reading(10.0, observed=time.time() - 3600))      # stale: a pull is due
    body = get("/api/limits")
    assert pulls == [] and body["pull"] is None
    assert all(row["note"] is None for row in body["rows"])

    async def go():
        stream = Stream(served(), "limits")
        try:
            return (await stream.next(PROC_WAIT_S))[1]
        finally:
            await stream.close()
            pagehandlers._current.poller.cancel()

    value = asyncio.run(go())
    assert pulls == [limits.PULL_TIMEOUT]
    assert (value["pull"]["tried"], value["pull"]["ok"]) == (True, False)
    assert get("/api/limits")["pull"] is None and len(pulls) == 1


def test_a_failed_pull_says_why_on_the_topics_codex_rows():
    value = pagehandlers.gather_limits()
    assert value["pull"] == {"tried": False, "ok": False, "reason": "the test makes no pull",
                             "via": None, "added": 0}
    codex = [row for row in value["rows"] if row["harness"] == "codex"]
    assert codex and all(row["note"] == "no newer reading: the test makes no pull"
                         for row in codex)
    body = get("/api/limits")                    # the route asked for none, so says nothing
    assert body["pull"] is None
    assert all(row["note"] is None for row in body["rows"])


# --- Home's summary -------------------------------------------------------------------------

MINUTE = 60.0


def window_reading(harness: str, used: float | None, *, ago: float, now: float,
                   minutes: int = 300, resets: float | None = 3600.0,
                   limit_id: str | None = None) -> Reading:
    """A reading of one window taken `ago` seconds before `now`, resetting `resets`
    seconds after `now` (None for a reading with no reset)."""
    main = readings.PLAN_LIMIT if harness == "claude" else readings.CODEX_LIMIT
    slot = "primary" if minutes == readings.FIVE_HOUR else "secondary"
    return Reading(harness, limit_id or main, minutes, slot, used,
                   None if resets is None else now + resets, now - ago, "rollout", "thread-1")


def test_the_summary_is_the_one_route_the_gateway_reaches_and_carries_no_mark():
    exported = loopback().export(page.PAGE)
    routes = {route["path"]: route for route in exported["routes"]}
    assert [path for path, route in routes.items() if route["gateway"]] == ["/api/summary"]
    summary = routes["/api/summary"]
    assert (summary["kind"], summary["query"], summary["stream"]) == ("read", {}, False)
    assert not summary["confirmed"]
    assert {key: _marks(shape, key) for key, shape in summary["returns"].items()} == {
        "now": {}, "limits": {}, "plans": {}, "cost": {}}


def test_the_summary_takes_the_fresh_main_windows_of_the_harness_read_last():
    now = time.time()
    put_readings(
        window_reading("codex", 41.0, ago=2 * MINUTE, now=now),
        window_reading("codex", 60.0, ago=2 * MINUTE, now=now, minutes=readings.SEVEN_DAY,
                       resets=3 * 86400),
        window_reading("claude", 49.0, ago=MINUTE, now=now),
        window_reading("claude", 12.0, ago=5 * MINUTE, now=now, minutes=readings.SEVEN_DAY,
                       resets=4 * 86400))
    body = get("/api/summary")
    assert set(body) == {"now", "limits", "plans", "cost"} and body["cost"] is None
    opened = {row["window_minutes"]: row["opened"] for row in get("/api/limits")["rows"]
              if row["harness"] == "claude"}
    assert body["limits"] == {
        "harness": "claude", "observed_at": limits.iso(now - MINUTE),
        "seen_at": limits.iso(now - MINUTE),
        "windows": [
            {"window": "5h", "used_percent": 49.0, "resets_at": limits.iso(now + 3600),
             "full_at": None, "opened": opened[readings.FIVE_HOUR]},
            {"window": "7d", "used_percent": 12.0, "resets_at": limits.iso(now + 4 * 86400),
             "full_at": None, "opened": opened[readings.SEVEN_DAY]}]}
    assert opened[readings.FIVE_HOUR] == limits.iso(now + 3600 - 5 * 3600)


def test_the_summary_plans_hold_every_harness_in_the_limits_order():
    now = time.time()
    put_readings(
        window_reading("codex", 41.0, ago=MINUTE, now=now),
        window_reading("codex", 60.0, ago=MINUTE, now=now, minutes=readings.SEVEN_DAY,
                       resets=3 * 86400),
        window_reading("claude", 49.0, ago=2 * MINUTE, now=now))
    body = get("/api/summary")
    assert [plan["harness"] for plan in body["plans"]] == ["claude", "codex"]
    assert body["plans"][1] == body["limits"]
    codex = body["plans"][1]
    assert (codex["observed_at"], codex["seen_at"]) == (limits.iso(now - MINUTE),) * 2
    assert [(w["window"], w["used_percent"]) for w in codex["windows"]] == [
        ("5h", 41.0), ("7d", 60.0)]
    rows = {row["window_minutes"]: row for row in get("/api/limits")["rows"]
            if row["harness"] == "codex"}
    assert [w["opened"] for w in codex["windows"]] == [
        rows[readings.FIVE_HOUR]["opened"], rows[readings.SEVEN_DAY]["opened"]]


def test_with_no_main_window_read_there_are_no_plans():
    now = time.time()
    put_readings(window_reading("codex", 80.0, ago=MINUTE, now=now, limit_id="codex_other"))
    body = get("/api/summary")
    assert (body["limits"], body["plans"]) == (None, [])


def test_the_summary_counts_from_the_last_report_of_the_figures():
    now = time.time()
    reset = now + 3600
    result = [{"kind": "five_hour", "percentUsed": 49, "resetsAt": reset}]
    readings.add_claude(result, observed_at=now - 10 * MINUTE, session_id="s", now=now)
    readings.add_claude(result, observed_at=now - MINUTE, session_id="s", now=now)
    put_readings(window_reading("codex", 7.0, ago=5 * MINUTE, now=now))
    found = get("/api/summary")["limits"]
    assert found["harness"] == "claude"
    assert found["observed_at"] == limits.iso(now - 10 * MINUTE)
    assert found["seen_at"] == limits.iso(now - MINUTE)
    five = [row for row in get("/api/limits")["rows"]
            if row["harness"] == "claude" and row["label"] == "5h"][0]
    assert five["observed_at"] == limits.iso(now - 10 * MINUTE)
    assert five["seen_at"] == limits.iso(now - MINUTE)


def test_a_newer_codex_reading_wins_over_an_older_claude_one():
    now = time.time()
    put_readings(window_reading("claude", 49.0, ago=10 * MINUTE, now=now),
                 window_reading("codex", 7.0, ago=MINUTE, now=now))
    found = get("/api/summary")["limits"]
    assert (found["harness"], found["observed_at"]) == ("codex", limits.iso(now - MINUTE))
    assert [w["window"] for w in found["windows"]] == ["5h"]


def test_a_reset_or_unavailable_main_window_is_not_taken():
    now = time.time()
    put_readings(window_reading("codex", 41.0, ago=MINUTE, now=now, resets=None),
                 window_reading("codex", None, ago=MINUTE, now=now,
                                minutes=readings.SEVEN_DAY, resets=86400))
    rows = {row["label"]: row["state"] for row in get("/api/limits")["rows"]
            if row["harness"] == "codex"}
    assert rows == {"5h": "reset", "7d": "unavailable"}
    assert get("/api/summary")["limits"] is None
    put_readings(window_reading("claude", 20.0, ago=20 * MINUTE, now=now))
    found = get("/api/summary")["limits"]
    assert found["harness"] == "claude"            # the newer Codex rows are not taken
    assert [w["window"] for w in found["windows"]] == ["5h"]


def test_a_limit_that_is_not_the_main_one_is_not_taken():
    now = time.time()
    put_readings(window_reading("codex", 80.0, ago=MINUTE, now=now, limit_id="codex_other"),
                 window_reading("codex", 30.0, ago=MINUTE, now=now, minutes=90))
    assert {row["limit_id"] for row in get("/api/limits")["rows"]
            if row["state"] == "fresh"} == {"codex_other", "codex"}
    assert get("/api/summary")["limits"] is None


def test_a_window_that_fills_before_its_reset_carries_its_full_at():
    now = time.time()
    put_readings(*(window_reading("codex", used, ago=ago * MINUTE, now=now)
                   for used, ago in ((30.0, 50), (50.0, 30), (70.0, 10))))
    (five,) = [row for row in get("/api/limits")["rows"]
               if row["harness"] == "codex" and row["label"] == "5h"]
    assert five["full_at"] is not None
    (window,) = get("/api/summary")["limits"]["windows"]
    assert window["full_at"] == five["full_at"] and window["used_percent"] == 70.0


def test_no_reading_and_no_cost_give_two_nulls():
    before = time.time()
    body = get("/api/summary")
    assert before <= body["now"] <= time.time()
    assert (body["limits"], body["cost"]) == (None, None)


@pytest.fixture
def two_days(monkeypatch):
    """An index of two days: on the first, one request of each of two priced models; on
    the second, a model the price table lacks."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    first, second = (at(f"2026-10-0{d}T12:00") for d in (1, 2))
    conn = store.open_index()
    try:
        source(conn, "/p/s1.jsonl", [request("r1", first), request("r2", first + 60, model="m-b"),
                                     request("r3", second, model="mystery-9")],
               session_id="s1", cwd="/w/app")
    finally:
        conn.close()


def test_todays_cost_is_summed_over_its_models(two_days, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 1))
    cost = get("/api/summary")["cost"]
    rows = [row for row in get("/api/cost")["rows"] if row["period"] == "2026-10-01"]
    assert {row["model"] for row in rows} == {"m-a", "m-b"}
    assert cost == {"day": "2026-10-01", "dollars": pytest.approx(0.006), "complete": True}
    assert cost["dollars"] == pytest.approx(sum(row["cost"] for row in rows))


def test_an_unpriced_model_makes_todays_cost_incomplete(two_days, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 2))
    assert get("/api/summary")["cost"] == {"day": "2026-10-02", "dollars": 0.0,
                                           "complete": False}


def test_a_day_with_no_request_has_no_cost(two_days, monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 3))
    assert get("/api/summary")["cost"] is None


def test_with_no_index_the_cost_is_null_and_no_index_is_made():
    now = time.time()
    put_readings(window_reading("codex", 41.0, ago=MINUTE, now=now))
    body = get("/api/summary")
    assert body["cost"] is None and body["limits"]["harness"] == "codex"
    assert not store.index_path().exists()


def test_an_index_from_a_newer_usage_leaves_the_cost_null(seeded):
    _set_version(store.INDEX_VERSION + 1)
    assert refused("/api/cost")
    assert get("/api/summary")["cost"] is None


def test_the_summary_never_pulls_codex_however_stale_its_reading(pulls):
    now = time.time()
    put_readings(window_reading("codex", 10.0, ago=120 * MINUTE, now=now))
    found = get("/api/summary")["limits"]
    assert pulls == []
    assert (found["harness"], found["observed_at"]) == ("codex", limits.iso(now - 120 * MINUTE))
    pagehandlers.gather_limits()                       # the poller's gather does pull
    assert pulls == [limits.PULL_TIMEOUT]


# --- one window opened ----------------------------------------------------------------------

HOUR = 3600.0


def codex_window(used: float, ago: float, *, now: float, resets: float | None = None,
                 minutes: int = 300, session_id: str | None = "thread-1") -> Reading:
    """A Codex reading taken `ago` seconds before `now`, of a window that resets an hour
    after `now` unless `resets` says when."""
    return Reading("codex", "codex", minutes, "primary", used,
                   now + HOUR if resets is None else resets, now - ago, "rollout", session_id)


def codex_session(conn, sid: str, *times: float, input_tokens: int = 1000) -> None:
    source(conn, f"/c/{sid}.jsonl",
           [request(f"{sid}-{n}", ts, harness="codex", input_tokens=input_tokens)
            for n, ts in enumerate(times)],
           lane="codex", harness="codex", session_id=sid, cwd="/w/app")


def test_an_opened_window_sends_its_periods_first_and_last_reading(monkeypatch):
    monkeypatch.setattr(pagehandlers, "_today", lambda: dt.date(2026, 10, 3))
    now = time.time()
    put_readings(codex_window(90.0, 6 * HOUR, now=now, resets=now - 4 * HOUR),   # before
                 codex_window(5.0, 3 * HOUR, now=now), codex_window(20.0, HOUR, now=now),
                 codex_window(42.0, 60, now=now))
    before = time.time()
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert set(body) == set(page.OPENED_WINDOW)
    assert before <= body["now"] <= time.time() and body["today"] == "2026-10-03"
    assert (body["harness"], body["limit_id"], body["window_minutes"]) == ("codex", "codex",
                                                                          300)
    assert (body["resets_at"], body["used_percent"]) == (limits.iso(now + HOUR), 42.0)
    assert body["opened"] == limits.iso(now - 4 * HOUR)
    assert body["readings"] == {
        "count": 3,
        "first": {"at": limits.iso(now - 3 * HOUR), "used_percent": 5.0},
        "last": {"at": limits.iso(now - 60), "used_percent": 42.0,
                 "session": ref("codex", "thread-1")}}
    (row,) = [r for r in get("/api/limits")["rows"]
              if (r["harness"], r["label"]) == ("codex", "5h")]
    assert (row["opened"], row["resets_at"], row["observed_at"], row["used_percent"]) == (
        body["opened"], body["resets_at"], body["readings"]["last"]["at"],
        body["used_percent"])


def test_a_window_read_once_has_no_first_reading():
    now = time.time()
    put_readings(codex_window(7.0, 60, now=now))
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert body["readings"] == {
        "count": 1, "first": None,
        "last": {"at": limits.iso(now - 60), "used_percent": 7.0,
                 "session": ref("codex", "thread-1")}}
    assert body["opened"] == limits.iso(now - 4 * HOUR)


def test_a_window_whose_one_reading_shows_no_use_has_no_start_and_no_sessions(seeded):
    now = time.time()
    put_readings(codex_window(0.0, 60, now=now))
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert (body["opened"], body["used"], body["readings"]["count"]) == (None, None, 1)


def test_an_opened_window_is_refused_with_no_store_and_makes_none():
    text = refused("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert text == "there is no fresh reading of this window"
    assert not readings.path().exists()


def test_an_opened_window_needs_a_fresh_row(monkeypatch):
    now = time.time()
    put_readings(codex_window(80.0, 2 * HOUR, now=now, resets=now - 60),      # has reset
                 codex_window(30.0, 60, now=now, minutes=10080),
                 Reading("claude", "plan", 300, "five_hour", 12.0, now + HOUR, now - 60,
                         "session-usage", "s1"))
    asked = {"harness": "codex", "limit_id": "codex", "minutes": 300}
    assert refused("/api/window", **asked) == "there is no fresh reading of this window"
    assert refused("/api/window", **{**asked, "minutes": 60}).startswith("there is no")
    assert refused("/api/window", **{**asked, "limit_id": "other"}).startswith("there is no")
    assert "1 or more" in refused("/api/window", **{**asked, "minutes": 0})
    assert get("/api/window", **{**asked, "minutes": 10080})["used_percent"] == 30.0
    claude = {"harness": "claude", "limit_id": "plan", "minutes": 300}
    assert get("/api/window", **claude)["used_percent"] == 12.0
    monkeypatch.setattr(limits, "_turns_available", lambda: False)     # as limits() has it
    assert all(row["state"] == "unavailable" for row in get("/api/limits")["rows"]
               if row["harness"] == "claude")
    assert refused("/api/window", **claude) == "there is no fresh reading of this window"
    for query in ({**asked, "harness": "opencode"}, {"harness": "codex", "minutes": 300},
                  {"harness": "codex", "limit_id": "codex"}):
        status, _ = asyncio.run(ask(served(), "/api/window", query))
        assert status == 400, query


def test_an_opened_window_writes_nothing_and_pulls_nothing(pulls):
    now = time.time()
    put_readings(codex_window(10.0, 2 * HOUR, now=now))             # stale: a pull is due
    conn = readings.open_store()
    try:
        conn.execute("INSERT INTO readings (harness, limit_id, window_minutes, observed_at,"
                     " source) VALUES ('codex', 'codex', 300, ?, 'rollout')",
                     (now - 30 * 86400,))                           # past the history cap
    finally:
        conn.close()
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert body["readings"]["count"] == 1 and pulls == []
    conn = readings.open_store()
    try:
        assert readings.last_prune(conn) is None
        assert readings.last_failed_pull(conn) is None
        assert conn.execute("SELECT count(*) FROM readings").fetchone()[0] == 2
    finally:
        conn.close()


def test_a_scoped_limit_opens_with_its_readings_and_no_sessions(seeded):
    now = time.time()
    put_readings(*(Reading("claude", "opus", 10080, "seven_day_opus", used, now + 86400,
                           now - ago, "session-usage", "s1")
                   for used, ago in ((3.0, 7200), (4.0, 60))))
    body = get("/api/window", harness="claude", limit_id="opus", minutes=10080)
    assert body["opened"] == limits.iso(now - 6 * 86400)
    assert body["readings"]["count"] == 2 and body["readings"]["first"] is not None
    assert body["used"] is None
    assert "model_family" not in body


def test_a_limit_that_is_not_the_main_one_lists_no_sessions(seeded):
    now = time.time()
    put_readings(Reading("claude", "oauth_apps", 10080, "seven_day_oauth_apps", 4.0,
                         now + 86400, now - 60, "session-usage", "s1"),
                 Reading("codex", "codex_other", 300, "primary", 30.0, now + HOUR, now - 60,
                         "rollout", "thread-1"),
                 codex_window(20.0, 60, now=now))
    apps = get("/api/window", harness="claude", limit_id="oauth_apps", minutes=10080)
    other = get("/api/window", harness="codex", limit_id="codex_other", minutes=300)
    main = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    for body in (apps, other):
        assert body["opened"] is not None
        assert body["used"] is None
    assert main["used"] is not None


def test_a_main_window_lists_the_sessions_that_used_it_since_it_opened(monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    now = time.time()
    opened = now - 4 * HOUR
    put_readings(codex_window(20.0, 2 * HOUR, now=now), codex_window(42.0, 60, now=now))
    conn = store.open_index()
    try:
        codex_session(conn, "both-sides", opened - HOUR, opened + 60, opened + 120)
        codex_session(conn, "before", opened - 2 * HOUR, opened - 1)
        codex_session(conn, "dear", opened + 600, input_tokens=50_000)
        codex_session(conn, "at-the-start", opened, input_tokens=20_000)
        source(conn, "/p/other.jsonl", [request("o1", opened + 60, input_tokens=90_000)],
               session_id="other-harness", cwd="/w/app")
    finally:
        conn.close()
    used = get("/api/window", harness="codex", limit_id="codex", minutes=300)["used"]
    assert used["since"] == limits.iso(opened)
    assert [(row["session_id"], row["requests"]) for row in used["rows"]] == [
        ("dear", 1), ("at-the-start", 1), ("both-sides", 2)]
    assert all(set(row) == {*page.SESSION_REF, "requests", "cost"}
               and row["harness"] == "codex" for row in used["rows"])
    assert (used["count"], used["requests"], used["complete"]) == (3, 4, True)
    assert used["cost"] == pytest.approx(sum(row["cost"] for row in used["rows"]))
    whole = get("/api/sessions", harness="codex")
    assert whole["count"] == 4 and whole["total"]["requests"] == 7


def test_a_window_lists_its_ten_dearest_sessions_under_a_total_of_all(monkeypatch):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    now = time.time()
    put_readings(codex_window(42.0, 60, now=now))
    conn = store.open_index()
    try:
        for n in range(12):
            codex_session(conn, f"s{n:02d}", now - HOUR + n, input_tokens=1000 * (n + 1))
        codex_session(conn, "unpriced", now - HOUR, input_tokens=10)
        source(conn, "/c/unpriced-2.jsonl",
               [request("u2", now - HOUR, harness="codex", model="mystery-9")],
               lane="codex", harness="codex", session_id="unpriced-2", cwd="/w/app")
    finally:
        conn.close()
    used = get("/api/window", harness="codex", limit_id="codex", minutes=300)["used"]
    assert [row["session_id"] for row in used["rows"]] == [f"s{n:02d}" for n in
                                                           range(11, 1, -1)]
    assert (used["count"], used["requests"], used["complete"]) == (14, 14, False)
    assert used["cost"] > sum(row["cost"] for row in used["rows"])


def test_a_window_with_no_index_to_read_says_nothing_of_its_sessions():
    put_readings(codex_window(42.0, 60, now=time.time()))
    asked = {"harness": "codex", "limit_id": "codex", "minutes": 300}
    body = get("/api/window", **asked)
    assert body["used"] is None and body["opened"] is not None
    assert not store.index_path().exists()
    store.open_index().close()
    assert get("/api/window", **asked)["used"] == {
        "since": body["opened"], "count": 0, "requests": 0, "cost": 0.0,
        "complete": True, "rows": []}
    _set_version(store.INDEX_VERSION - 1)
    assert get("/api/window", **asked)["used"] is None
    conn = sqlite3.connect(store.index_path())
    try:
        conn.execute(f"PRAGMA user_version = {store.INDEX_VERSION + 1}")
    finally:
        conn.close()
    assert "newer than" in refused("/api/window", **asked)


# --- what names a session -------------------------------------------------------------------

T0 = at("2026-10-01T12:00")


@pytest.fixture
def named(monkeypatch, names):
    """Sessions the stand-in sessions module holds and ones it does not: a Claude session
    with a typed name and one with none, a Codex thread and an OpenCode session it holds,
    a Claude session whose record is gone, and a file with no session id."""
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        source(conn, "/p/typed.jsonl", [request("n1", T0, input_tokens=9000)],
               session_id="typed", cwd="/w/index-says", title="A title the harness made")
        source(conn, "/p/plain.jsonl", [request("p1", T0 + 60, input_tokens=8000)],
               session_id="plain", cwd="/w/app")
        source(conn, "/c/thread.jsonl", [request("c1", T0 + 120, harness="codex", input_tokens=7000)],
               lane="codex", harness="codex", session_id="thread", rank=1, cwd="/w/tool")
        source(conn, "/oc/opencode.db", [request("o1", T0 + 180, harness="opencode",
                                                 input_tokens=6000)],
               lane="opencode", harness="opencode", part="ses_a", session_id="ses_a",
               rank=2, cwd="/w/oc", title="A title of unknown hand")
        source(conn, "/p/gone.jsonl", [request("g1", T0 - 86_400, input_tokens=5000),
                                       request("g2", T0 + 240, input_tokens=5000)],
               session_id="gone", cwd="/w/gone")
        source(conn, "/p/loose.jsonl", [request("l1", T0 + 300, input_tokens=10)],
               session_id=None, cwd="/w/loose")
    finally:
        conn.close()
    names.held = {
        ("claude", "typed"): {"name": "fix the tests", "folder": "/w/app",
                              "started": T0 - 30},
        ("claude", "plain"): {"folder": "/w/app", "started": T0 + 50},
        ("codex", "thread"): {"folder": "/w/tool", "started": T0 + 110},
        ("opencode", "ses_a"): {"folder": "/w/oc", "started": T0 + 170},
    }
    return names


def refs_of(rows) -> list[dict]:
    return [{key: row[key] for key in page.SESSION_REF} for row in rows]


#: The range the named sessions are read over: it leaves out the gone session's first day.
RANGE = {"utc": "true", "since": "2026-10-01"}


def test_each_sessions_row_carries_what_names_it(named):
    body = get("/api/sessions", **RANGE)
    assert refs_of(body["rows"]) == [
        # the name typed, and the folder and start of the session's record, not the index's
        ref("claude", "typed", name="fix the tests", work_dir="/w/app", started=T0 - 30,
            known=True),
        # no typed name: the page words the row from its folder and start
        ref("claude", "plain", work_dir="/w/app", started=T0 + 50, known=True),
        # a Codex thread and an OpenCode session have no name
        ref("codex", "thread", work_dir="/w/tool", started=T0 + 110, known=True),
        ref("opencode", "ses_a", work_dir="/w/oc", started=T0 + 170, known=True),
        # a record that is gone: the index's folder, and its earliest request for the
        # session, a day before the range
        ref("claude", "gone", work_dir="/w/gone", started=T0 - 86_400, known=False),
        # no session id: its folder alone, and nothing asked of it
        ref("claude", None, work_dir="/w/loose", known=None),
    ]
    assert named.asked == [[("claude", "typed"), ("claude", "plain"), ("codex", "thread"),
                            ("opencode", "ses_a"), ("claude", "gone")]]
    gone = body["rows"][4]
    assert gone["first_ts"] == T0 + 240 and gone["requests"] == 1 and gone["cost"] > 0
    assert not any("title" in row for row in body["rows"])


def test_a_session_in_a_root_not_listed_whole_is_not_said_to_be_gone(named):
    named.unlisted = ["claude"]
    rows = get("/api/sessions", **RANGE)["rows"]
    assert refs_of(rows) == [
        # one the sessions module still answered is known
        ref("claude", "typed", name="fix the tests", work_dir="/w/app", started=T0 - 30,
            known=True),
        ref("claude", "plain", work_dir="/w/app", started=T0 + 50, known=True),
        ref("codex", "thread", work_dir="/w/tool", started=T0 + 110, known=True),
        ref("opencode", "ses_a", work_dir="/w/oc", started=T0 + 170, known=True),
        # one it did not was not looked for everywhere: no start stands in
        ref("claude", "gone", work_dir="/w/gone", known=None),
        ref("claude", None, work_dir="/w/loose", known=None),
    ]


def test_a_record_that_gives_no_dir_or_start_keeps_the_index_dir_and_no_start(named):
    named.held["claude", "plain"] = {}
    row = get("/api/sessions", **RANGE)["rows"][1]
    assert refs_of([row]) == [ref("claude", "plain", work_dir="/w/app", known=True)]
    assert row["first_ts"] == T0 + 60


def test_the_answer_goes_out_unnamed_when_the_sessions_module_raises(named, caplog):
    named.error = ValueError("the roots broke")
    with caplog.at_level(logging.ERROR, logger="moxi.usage.page"):
        body = get("/api/sessions", **RANGE)
        again = get("/api/sessions", **RANGE)
        one = get("/api/session", session="typed", harness="claude")
    assert refs_of(body["rows"]) == [
        ref("claude", "typed", work_dir="/w/index-says", known=None),
        ref("claude", "plain", work_dir="/w/app", known=None),
        ref("codex", "thread", work_dir="/w/tool", known=None),
        ref("opencode", "ses_a", work_dir="/w/oc", known=None),
        ref("claude", "gone", work_dir="/w/gone", known=None),
        ref("claude", None, work_dir="/w/loose", known=None)]
    assert again["rows"] == body["rows"] and body["count"] == 6
    assert body["rows"][0]["cost"] > 0 and body["rows"][0]["context"] is not None
    assert one["ref"] == ref("claude", "typed", work_dir="/w/index-says", known=None)
    assert len(named.asked) == 3
    assert len([r for r in caplog.records if r.exc_info]) == 1      # once per class


def test_a_sessions_module_that_cannot_name_sessions_is_a_call_that_raised(
        named, monkeypatch, caplog):
    real = modules.load

    def older(name, **kwargs):
        if name == "sessions":
            assert kwargs == {"interface": 5}
            return SimpleNamespace(ok=False, reason="sessions offers no interface 5")
        return real(name, **kwargs)

    monkeypatch.setattr(pagehandlers, "_session_facts", ASK_SESSIONS)
    monkeypatch.setattr(modules, "load", older)
    with caplog.at_level(logging.ERROR, logger="moxi.usage.page"):
        rows = get("/api/sessions", top="2", **RANGE)["rows"]
    assert refs_of(rows) == [ref("claude", "typed", work_dir="/w/index-says", known=None),
                             ref("claude", "plain", work_dir="/w/app", known=None)]
    assert "sessions offers no interface 5" in caplog.text


def test_the_page_asks_for_sessions_names_through_interface_5():
    found = modules.load("sessions", interface=5)
    assert found.ok, found.reason
    assert callable(found.api.session_facts)
    # usage never admits a sessions older than 0.2.8, the first with interface 5, and
    # admits the one installed.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    [needed] = [line for line in project["dependencies"] if line.startswith("moxi-sessions")]
    floor = re.fullmatch(r"moxi-sessions>=(\d+)\.(\d+)\.(\d+),<0\.3", needed)
    assert floor is not None, needed
    least = tuple(int(part) for part in floor.groups())
    assert least >= (0, 2, 8)
    assert tuple(int(part) for part in metadata.version("moxi-sessions").split(".")[:3]) >= least


def test_the_ui_extra_asks_for_the_kit_the_page_draws_with():
    # The page draws the context bar's several mark ticks with the kit's meter, and its
    # strip, harness switch, popovers and sparklines with the kit's tabs, switch, popover and
    # spark: 0.2.9 is the first moxi-ui with them all, and an older meter reads several
    # ticks as no number.
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    [needed] = [line for line in project["optional-dependencies"]["ui"] if line.startswith("moxi-ui")]
    floor = re.fullmatch(r"moxi-ui>=(\d+)\.(\d+)\.(\d+),<0\.3", needed)
    assert floor is not None, needed
    least = tuple(int(part) for part in floor.groups())
    assert least >= (0, 2, 9)
    assert tuple(int(part) for part in metadata.version("moxi-ui").split(".")[:3]) >= least


def test_an_answer_of_200_rows_asks_the_sessions_module_once(monkeypatch, names):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    conn = store.open_index()
    try:
        for n in range(205):
            source(conn, f"/p/s{n:03d}.jsonl", [request(f"r{n}", T0 + n, input_tokens=1000 + n)],
                   session_id=f"s{n:03d}", cwd="/w/app")
    finally:
        conn.close()
    body = get("/api/sessions", utc="true")
    assert (len(body["rows"]), body["count"], body["more"]) == (200, 205, 5)
    assert len(names.asked) == 1 and len(names.asked[0]) == 200
    assert names.asked[0] == [("claude", row["session_id"]) for row in body["rows"]]
    names.asked.clear()
    assert len(get("/api/sessions", utc="true", top="5", skip="200")["rows"]) == 5
    assert [len(keys) for keys in names.asked] == [5]
    names.asked.clear()
    assert get("/api/sessions", utc="true", until="2026-09-01")["rows"] == []
    assert names.asked == []                      # no row sent, nothing asked


def test_one_session_carries_what_names_it(named):
    typed = get("/api/session", session="typed", harness="claude")
    assert set(typed) == set(page.SESSION)
    assert typed["ref"] == ref("claude", "typed", name="fix the tests", work_dir="/w/app",
                               started=T0 - 30, known=True)
    assert named.asked == [[("claude", "typed")]]
    # with no harness asked for: the one that holds a session of that id
    assert get("/api/session", session="thread")["ref"] == ref(
        "codex", "thread", work_dir="/w/tool", started=T0 + 110, known=True)
    # a record that is gone, whatever the range: the index's folder and first request
    gone = get("/api/session", session="gone", harness="claude", since="2026-10-01")
    assert gone["ref"] == ref("claude", "gone", work_dir="/w/gone", started=T0 - 86_400)
    # a session the index does not hold, under a harness and under none
    assert get("/api/session", session="nobody", harness="codex")["ref"] == ref(
        "codex", "nobody")
    assert get("/api/session", session="nobody")["ref"] is None


def test_one_session_of_an_id_two_harnesses_hold_is_named_only_under_a_harness(names):
    conn = store.open_index()
    try:
        source(conn, "/p/both.jsonl", [request("b1", T0)], session_id="both", cwd="/w/a")
        source(conn, "/c/both.jsonl", [request("b2", T0 + 1, harness="codex")],
               lane="codex", harness="codex", session_id="both", rank=1, cwd="/w/b")
    finally:
        conn.close()
    assert get("/api/session", session="both")["ref"] is None
    assert names.asked == []
    assert get("/api/session", session="both", harness="codex")["ref"] == ref(
        "codex", "both", work_dir="/w/b", started=T0 + 1)


def test_an_opened_window_names_its_last_readings_session_and_the_sessions_listed(
        monkeypatch, names):
    monkeypatch.setattr(models, "table", lambda *a, **k: table())
    now = time.time()
    opened = now - 4 * HOUR
    put_readings(codex_window(20.0, 2 * HOUR, now=now, session_id="earlier"),
                 codex_window(42.0, 60, now=now, session_id="reader"))
    conn = store.open_index()
    try:
        codex_session(conn, "reader", opened - HOUR, opened + 60)
        codex_session(conn, "dear", opened + 600, input_tokens=50_000)
        codex_session(conn, "gone", opened - 2 * HOUR, opened + 30, input_tokens=20_000)
    finally:
        conn.close()
    names.held = {("codex", "reader"): {"folder": "/w/reader", "started": opened - 2 * HOUR},
                  ("codex", "dear"): {"folder": "/w/app", "started": opened + 590}}
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert body["readings"]["last"]["session"] == ref(
        "codex", "reader", work_dir="/w/reader", started=opened - 2 * HOUR, known=True)
    assert "session" not in body["readings"]["first"]
    assert [{key: row[key] for key in page.SESSION_REF} for row in body["used"]["rows"]] == [
        ref("codex", "dear", work_dir="/w/app", started=opened + 590, known=True),
        # gone: its start is its earliest request in the index, before the window opened
        ref("codex", "gone", work_dir="/w/app", started=opened - 2 * HOUR, known=False),
        ref("codex", "reader", work_dir="/w/reader", started=opened - 2 * HOUR, known=True)]
    assert [(row["session_id"], row["requests"]) for row in body["used"]["rows"]] == [
        ("dear", 1), ("gone", 1), ("reader", 1)]
    # one call, the reading's session asked once though it is also listed
    assert names.asked == [[("codex", "reader"), ("codex", "dear"), ("codex", "gone")]]


def test_an_opened_windows_reading_names_a_session_the_index_may_not_hold(names):
    now = time.time()
    put_readings(codex_window(42.0, 60, now=now, session_id="unindexed"))
    asked = {"harness": "codex", "limit_id": "codex", "minutes": 300}
    last = get("/api/window", **asked)["readings"]["last"]
    assert last["session"] == ref("codex", "unindexed")       # looked for, held nowhere
    names.held = {("codex", "unindexed"): {"folder": "/w/live", "started": now - HOUR}}
    assert get("/api/window", **asked)["readings"]["last"]["session"] == ref(
        "codex", "unindexed", work_dir="/w/live", started=now - HOUR, known=True)
    assert not store.index_path().exists()


def test_an_opened_windows_reading_that_names_no_session_has_none(names):
    put_readings(codex_window(42.0, 60, now=time.time(), session_id=None))
    body = get("/api/window", harness="codex", limit_id="codex", minutes=300)
    assert body["readings"]["last"]["session"] is None
    assert names.asked == []


NAMES_ON_REAL_ROOTS = textwrap.dedent("""
    import json, sys
    from moxi_usage import pagehandlers
    pairs = [tuple(pair) for pair in json.loads(sys.argv[1])]
    ref = pagehandlers._refs(pairs, work_dirs=pairs)
    print(json.dumps([ref(harness, sid) for harness, sid in pairs]))
""")


def test_names_come_from_the_sessions_modules_own_read_of_the_roots(monkeypatch, tmp_path):
    """The page server's own call, in a process of its own as the page server is one:
    over records written under the harness homes, with the index beside them."""
    import os

    start = at("2026-10-01T12:00")
    claude_root = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects"
    ids = {name: f"0190b000-0000-7000-8000-{n:012x}"
           for n, name in enumerate(("typed", "plain", "titled", "gone"), 1)}
    for name, lines in (("typed", [("custom", "fix the tests")]), ("plain", []),
                        ("titled", [("ai", "A title the harness made")])):
        record = sessions.testing.ClaudeTranscript(
            claude_root, session_id=ids[name], cwd="/work/proj-a", project="-work-proj-a",
            start=start)
        record.user("Do the thing.", origin="human")
        for kind, text in lines:
            record.title(text, ai=kind == "ai")
        record.assistant("Done.")
        record.write()
    thread = "0190c000-0000-7000-8000-000000000001"
    rollout = sessions.testing.CodexRollout(Path(os.environ["CODEX_HOME"]) / "sessions",
                                            thread_id=thread, cwd="/work/proj-b",
                                            start=start + 5)
    rollout.turn()
    rollout.user("Do the thing.")
    rollout.write()
    db = sessions.testing.OpenCodeDb(Path(os.environ["XDG_DATA_HOME"]) / "opencode")
    opencode = db.session(title="A title of unknown hand", work_dir="/work/proj-b",
                          at=start + 7)
    opencode.user("hello")
    db.write()
    conn = store.open_index()
    try:
        source(conn, "/p/gone.jsonl", [request("g1", start - 600), request("g2", start)],
               session_id=ids["gone"], cwd="/work/proj-gone")
        source(conn, "/p/typed.jsonl", [request("t1", start + 60)],
               session_id=ids["typed"], cwd="/work/index-says")
    finally:
        conn.close()
    pairs = [("claude", ids["typed"]), ("claude", ids["plain"]), ("claude", ids["titled"]),
             ("codex", thread), ("opencode", opencode.id), ("claude", ids["gone"])]
    done = subprocess.run([sys.executable, "-c", NAMES_ON_REAL_ROOTS, json.dumps(pairs)],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.strip().splitlines()[-1]) == [
        ref("claude", ids["typed"], name="fix the tests", work_dir="/work/proj-a",
            started=start, known=True),
        ref("claude", ids["plain"], work_dir="/work/proj-a", started=start, known=True),
        ref("claude", ids["titled"], work_dir="/work/proj-a", started=start, known=True),
        ref("codex", thread, work_dir="/work/proj-b", started=start + 5, known=True),
        ref("opencode", opencode.id, work_dir="/work/proj-b", started=start + 7, known=True),
        ref("claude", ids["gone"], work_dir="/work/proj-gone", started=start - 600)]


# --- the stream and its limits poller -------------------------------------------------------

def test_the_poller_publishes_limits_only_when_they_change(monkeypatch):
    monkeypatch.setattr(pagehandlers, "PERIOD", 0.1)
    put_readings(codex_reading(10.0))

    async def go():
        stream = Stream(served(), "limits")
        try:
            name, first = await stream.next(PROC_WAIT_S)
            assert name == "limits" and stream.status == 200
            assert set(first) == {"today", "rows", "pull", "notes"}
            assert await stream.none_within(0.6)
            put_readings(codex_reading(55.0, observed=time.time() - 5))
            _, later = await stream.next(PROC_WAIT_S)
            five = [r for r in later["rows"] if (r["harness"], r["label"]) == ("codex", "5h")]
            assert five[0]["used_percent"] == 55.0
            assert await stream.none_within(0.6)
        finally:
            await stream.close()

    asyncio.run(go())


def test_the_poller_starts_with_the_first_stream_and_runs_for_the_servers_life(monkeypatch):
    monkeypatch.setattr(pagehandlers, "PERIOD", 0.1)
    gathered = []
    gathering = threading.Event()
    real = pagehandlers.gather_limits

    def counted():
        gathering.set()
        gathered.append(1)
        try:
            return real()
        finally:
            gathering.clear()

    monkeypatch.setattr(pagehandlers, "gather_limits", counted)

    async def go():
        app = served()
        await ask(app, "/api/pass", method="POST")        # a pass alone starts no poller
        assert pagehandlers._current.poller is None and gathered == []
        one, two = Stream(app, "limits"), Stream(app, "index")
        await one.next(PROC_WAIT_S)
        feed = pagehandlers._current
        poller = feed.poller
        assert poller is not None and not poller.done()
        await asyncio.sleep(0.2)
        assert feed.poller is poller
        await one.close()
        await two.close()
        count = len(gathered)
        try:
            await until(lambda: len(gathered) > count)
        except TimeoutError as exc:
            exc.add_note(
                f"gather count did not grow: before={count}, after={len(gathered)}, "
                f"gather running={gathering.is_set()}"
            )
            raise
        assert feed.poller is poller and not poller.done()
        again = Stream(app, "limits")
        assert (await again.next(PROC_WAIT_S))[0] == "limits"
        assert feed.poller is poller
        await again.close()
        poller.cancel()

    asyncio.run(go())


def test_the_poller_outlives_a_gather_that_raises(monkeypatch, caplog):
    monkeypatch.setattr(pagehandlers, "PERIOD", 0.1)
    calls = []
    real = pagehandlers.gather_limits

    def flaky():
        calls.append(1)
        if len(calls) <= 2:
            raise RuntimeError("the readings broke")
        return real()

    monkeypatch.setattr(pagehandlers, "gather_limits", flaky)

    async def go():
        stream = Stream(served(), "limits")
        try:
            assert (await stream.next(PROC_WAIT_S))[0] == "limits"
        finally:
            await stream.close()

    with caplog.at_level(logging.ERROR, logger="moxi.usage.page"):
        asyncio.run(go())
    assert len([r for r in caplog.records if r.exc_info]) == 1


# --- adding a model price ------------------------------------------------------------------

PRICE_BODY = {"id": "new-model-1", "input": "1.25", "output": "6.5",
              "cache_read": "0.125", "cache_write_5m": "1.5625",
              "cache_write_1h": "2.5"}


def save_price(**changed) -> tuple[int, dict | None]:
    body = {**PRICE_BODY, **changed}
    return asyncio.run(ask(served(), "/api/model-price", method="POST", body=body))


def test_a_model_price_is_saved_and_read_back_from_model_facts():
    path = write_config("""
        [[model]]
        id = "mine-1"
        input = 2.0
        output = 8.0
    """)
    layout = Layout("usage")
    outside = (layout.data_dir(), layout.state_dir(), layout.cache_dir())
    assert not any(root.exists() for root in outside)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)
    assert facts.provenance.layer == "override"
    assert usage_api.model_facts("mine-1").input == 2.0
    assert path.exists() and not any(root.exists() for root in outside)


# The user's own config, laid out and commented by hand. The comment above `[prices]`
# belongs to that table, so a new row goes in after the last row's sub-table and before it.
HAND_ROWS = """\
# my usage config
[index]
workers = 2  # two is enough

# my own prices, kept by hand
[[model]]
id = "mine-1"   # the first
input = 1.0
output = 2.0
# no cache prices yet

[[model]]
# a prefix row
id = "mine-pre-2"
match = "prefix"
input = 3
output = 4.0  # trailing note
from = 2026-01-01
note = "a dated price"

[model.tiers.long]
above_tokens = 200000
input = 6.0
output = 8.0

"""
HAND_TAIL = """\
# the price file
[prices]
max_age_days = 60   # warn sooner
"""
NEW_ROW = """\
[[model]]
id = "new-model-1"
input = 1.25
output = 6.5
cache_read = 0.125
cache_write_5m = 1.5625
cache_write_1h = 2.5
"""


def test_a_model_price_joins_the_users_own_rows_as_one_more_table():
    path = write_config(HAND_ROWS + HAND_TAIL)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    assert path.read_text(encoding="utf-8") == HAND_ROWS + NEW_ROW + "\n" + HAND_TAIL
    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)
    assert facts.provenance.layer == "override"
    assert usage_api.model_facts("mine-1").output == 2.0
    assert usage_api.model_facts("mine-pre-2-turbo").input == 3.0


def test_a_first_model_price_is_written_as_a_table():
    path = write_config("# my usage config\n[index]\nworkers = 2  # two is enough\n")

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    assert path.read_text(encoding="utf-8") == (
        "# my usage config\n[index]\nworkers = 2  # two is enough\n\n" + NEW_ROW)
    assert usage_api.model_facts("new-model-1").output == 6.5


def test_a_model_that_already_has_a_user_row_has_its_prices_replaced():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        input = 2.0
        output = 8.0
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)
    assert path.read_text(encoding="utf-8").count('id = "new-model-1"') == 1


def test_a_save_for_a_model_with_only_a_past_dated_row_adds_a_row_and_keeps_the_old_one():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        input = 9.0
        output = 19.0
        cache_read = 0.9
        cache_write_5m = 11.0
        cache_write_1h = 12.0
        to = 2026-11-01
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    rows = tomllib.loads(path.read_text(encoding="utf-8"))["model"]
    assert len(rows) == 2
    dated = [row for row in rows if "to" in row]
    undated = [row for row in rows if "to" not in row]
    assert len(dated) == 1 and len(undated) == 1
    assert (dated[0]["input"], dated[0]["output"]) == (9.0, 19.0)
    assert (undated[0]["input"], undated[0]["output"], undated[0]["cache_read"],
            undated[0]["cache_write_5m"], undated[0]["cache_write_1h"]) == (
                1.25, 6.5, 0.125, 1.5625, 2.5)
    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)
    past = usage_api.model_facts(
        "new-model-1", at=dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc).timestamp())
    assert (past.input, past.output) == (9.0, 19.0)


def test_a_save_for_a_model_with_only_a_prefix_row_adds_an_exact_row():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        match = "prefix"
        input = 9.0
        output = 19.0
        cache_read = 0.9
        cache_write_5m = 11.0
        cache_write_1h = 12.0
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    rows = tomllib.loads(path.read_text(encoding="utf-8"))["model"]
    assert len(rows) == 2
    prefix = [row for row in rows if row.get("match") == "prefix"]
    exact = [row for row in rows if row.get("match", "exact") == "exact"]
    assert len(prefix) == 1 and len(exact) == 1
    assert (prefix[0]["input"], prefix[0]["output"]) == (9.0, 19.0)
    assert (exact[0]["input"], exact[0]["output"]) == (1.25, 6.5)
    assert usage_api.model_facts("new-model-1-turbo").input == 9.0
    assert usage_api.model_facts("new-model-1").input == 1.25


def test_a_save_replaces_the_undated_row_beside_a_dated_one():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        input = 9.0
        output = 19.0
        cache_read = 0.9
        cache_write_5m = 11.0
        cache_write_1h = 12.0
        to = 2026-11-01

        [[model]]
        id = "new-model-1"
        input = 2.0
        output = 8.0
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    rows = tomllib.loads(path.read_text(encoding="utf-8"))["model"]
    assert len(rows) == 2
    dated = [row for row in rows if "to" in row]
    undated = [row for row in rows if "to" not in row]
    assert (dated[0]["input"], dated[0]["output"]) == (9.0, 19.0)
    assert (undated[0]["input"], undated[0]["output"], undated[0]["cache_read"],
            undated[0]["cache_write_5m"], undated[0]["cache_write_1h"]) == (
                1.25, 6.5, 0.125, 1.5625, 2.5)


def test_a_save_replaces_the_dated_row_that_covers_today():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        window = 200000
        from = 2026-11-01
        note = "current price period"
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    rows = tomllib.loads(path.read_text(encoding="utf-8"))["model"]
    assert len(rows) == 1
    assert rows[0]["window"] == 200000
    assert rows[0]["from"] == dt.date(2026, 11, 1)
    assert rows[0]["note"] == "current price period"
    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)


def test_a_save_replaces_the_covering_dated_row_before_an_undated_one():
    path = write_config("""
        [[model]]
        id = "new-model-1"
        input = 9.0
        output = 19.0

        [[model]]
        id = "new-model-1"
        input = 2.0
        output = 8.0
        from = 2026-11-01
        to = 2099-01-01
    """)

    assert save_price() == (200, {"model": "new-model-1", "saved": True})

    rows = tomllib.loads(path.read_text(encoding="utf-8"))["model"]
    assert len(rows) == 2
    assert (rows[0]["input"], rows[0]["output"]) == (9.0, 19.0)
    assert "from" not in rows[0] and "to" not in rows[0]
    assert (rows[1]["input"], rows[1]["output"], rows[1]["cache_read"],
            rows[1]["cache_write_5m"], rows[1]["cache_write_1h"]) == (
                1.25, 6.5, 0.125, 1.5625, 2.5)
    assert (rows[1]["from"], rows[1]["to"]) == (dt.date(2026, 11, 1), dt.date(2099, 1, 1))
    facts = usage_api.model_facts("new-model-1")
    assert (facts.input, facts.output, facts.cache_read, facts.cache_write_5m,
            facts.cache_write_1h) == (1.25, 6.5, 0.125, 1.5625, 2.5)


def test_a_save_with_only_input_and_output_is_refused_without_a_write():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = asyncio.run(ask(
        served(), "/api/model-price", method="POST",
        body={"id": "new-model-1", "input": "1.25", "output": "6.5"}))

    assert status == 422
    assert body == {"refused": "Every box needs a number. Use 0 for a class the model never bills."}
    assert path.read_bytes() == before


def test_a_save_with_an_empty_cache_box_is_refused_without_a_write():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = save_price(cache_read="")

    assert status == 422
    assert body == {"refused": "Every box needs a number. Use 0 for a class the model never bills."}
    assert path.read_bytes() == before


def test_a_negative_model_price_is_refused_without_a_write():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = save_price(input="-0.01")

    assert status == 422 and body == {"refused": "Input must be a number of 0 or more"}
    assert path.read_bytes() == before


def test_a_non_number_model_price_is_refused_without_a_write():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = save_price(cache_read="nothing")

    assert status == 422
    assert body == {"refused": "Cache read must be a number of 0 or more"}
    assert path.read_bytes() == before


def test_a_non_number_cache_write_price_names_its_box():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = save_price(cache_write_5m="nothing")

    assert status == 422
    assert body == {"refused": "Cache write, 5 min must be a number of 0 or more"}
    assert path.read_bytes() == before


def test_an_empty_model_id_is_refused_without_a_write():
    path = write_config("[index]\nworkers = 2\n")
    before = path.read_bytes()

    status, body = save_price(id="  ")

    assert status == 422 and body == {"refused": "the model id cannot be empty"}
    assert path.read_bytes() == before


def test_a_config_error_is_refused_with_its_message_and_without_a_write():
    path = write_config("""
        [[model]]
        id = "broken-1"
        input = 2.0
    """)
    before = path.read_bytes()

    status, body = save_price()

    assert status == 422 and "gives prices or tiers but no output" in body["refused"]
    assert path.read_bytes() == before


def test_an_edit_between_the_model_price_draft_and_write_wins(monkeypatch):
    path = write_config("[index]\nworkers = 2\n")
    changed = "[index]\nworkers = 3\n"
    draft_text = moxi.config.draft_text

    def edit_after_draft(module, changes, **kwargs):
        drafted = draft_text(module, changes, **kwargs)
        if changes:
            path.write_text(changed, encoding="utf-8")
        return drafted

    monkeypatch.setattr(moxi.config, "draft_text", edit_after_draft)

    status, body = save_price()

    assert status == 409 and body == {"conflict": "the config changed; try again"}
    assert path.read_text(encoding="utf-8") == changed


# --- the pass -------------------------------------------------------------------------------

def test_the_pass_is_refused_with_no_index_and_builds_none():
    status, body = asyncio.run(ask(served(), "/api/pass", method="POST"))
    assert status == 422
    assert body["refused"] == "there is no index yet; run `moxi usage index` to build it"
    assert not store.index_path().exists()


def test_the_pass_is_refused_on_an_older_index_and_migrates_nothing():
    _set_version(store.INDEX_VERSION - 1)
    status, body = asyncio.run(ask(served(), "/api/pass", method="POST"))
    assert status == 422 and "run `moxi usage index` to bring it up" in body["refused"]
    conn = sqlite3.connect(store.index_path())
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == store.INDEX_VERSION - 1
    finally:
        conn.close()


def test_the_pass_is_refused_on_an_index_from_a_newer_usage():
    _set_version(store.INDEX_VERSION + 1)
    status, body = asyncio.run(ask(served(), "/api/pass", method="POST"))
    assert status == 422 and "newer than the" in body["refused"]


def test_the_pass_runs_once_at_a_time_holds_busy_and_publishes_index_at_start_and_end(
        seeded, monkeypatch):
    release = threading.Event()
    calls = []

    def slow_pass():
        calls.append(1)
        assert release.wait(10)
        return {"index": {"passed": True, "last_pass": LAST_PASS + 60, "note": None}}

    monkeypatch.setattr(pagehandlers, "_fresh_status", slow_pass)

    async def go():
        app = served()
        stream = Stream(app, "index")
        try:
            assert await stream.none_within(0.2)
            assert await ask(app, "/api/pass", method="POST") == (
                200, {"started": True, "running": True})
            assert await stream.next(PROC_WAIT_S) == ("index", {"running": True,
                                                                "last_pass": LAST_PASS,
                                                                "note": None})
            assert await ask(app, "/api/pass", method="POST") == (
                200, {"started": False, "running": True})
            _, health = await ask(app, "/api/health")
            assert health["open"]["busy"] == ["pass"]
            release.set()
            assert await stream.next(PROC_WAIT_S) == ("index", {"running": False,
                                                                "last_pass": LAST_PASS + 60,
                                                                "note": None})
            await until(lambda: not pagehandlers._current.running())
            _, health = await ask(app, "/api/health")
            assert health["open"]["busy"] == []
            assert calls == [1]
            assert await ask(app, "/api/pass", method="POST") == (
                200, {"started": True, "running": True})
            await pagehandlers._current.pass_task
            assert calls == [1, 1]
        finally:
            release.set()
            await stream.close()

    asyncio.run(go())


def test_a_pass_that_fails_ends_with_its_reason_on_the_index_topic(seeded, monkeypatch,
                                                                   caplog):
    def broken():
        raise OSError("the disk went away")

    monkeypatch.setattr(pagehandlers, "_fresh_status", broken)

    async def go():
        app = served()
        stream = Stream(app, "index")
        try:
            assert (await ask(app, "/api/pass", method="POST"))[0] == 200
            assert (await stream.next(PROC_WAIT_S))[1]["running"]
            _, end = await stream.next(PROC_WAIT_S)
            assert end == {"running": False, "last_pass": LAST_PASS,
                           "note": "the pass failed (OSError); the page server's log has "
                                   "the details"}
        finally:
            await stream.close()

    asyncio.run(go())


def transcript(root: Path, n: int) -> None:
    t = ClaudeTranscript(root, session_id=f"0190d000-0000-7000-8000-{n:012d}",
                         project=f"-work-p{n}")
    t.user("go")
    t.assistant("ok", usage=usage(output=10 + n), request_id=f"req_{n}")
    t.write()


def test_a_catch_up_pass_over_many_new_sources_reads_them_on_the_pool(monkeypatch):
    claude = Path(sessions.root("claude"))
    transcript(claude, 0)
    first = index.pass_(projects=None, workers=1)
    write_config("[index]\nworkers = 2\n")
    many = index.POOL_ABOVE + 2
    for n in range(1, many + 1):
        transcript(claude, n)
    pooled = []
    real = index._read_pooled

    def spy(run, tasks, count):
        pooled.append((len(tasks), count))
        return real(run, tasks, count)

    monkeypatch.setattr(index, "_read_pooled", spy)

    async def go():
        app = served()
        stream = Stream(app, "index")
        try:
            assert await ask(app, "/api/pass", method="POST") == (
                200, {"started": True, "running": True})
            assert (await stream.next(PROC_WAIT_S))[1]["last_pass"] == first.finished_at
            _, end = await stream.next(120)
            await pagehandlers._current.pass_task
            return end
        finally:
            await stream.close()

    end = asyncio.run(go())
    assert pooled == [(many, 2)]
    assert end["running"] is False and end["note"] is None
    assert end["last_pass"] > first.finished_at
    body = get("/api/sessions", top="1")
    assert body["count"] == many + 1
    assert body["total"]["output"] == sum(10 + n for n in range(many + 1))


# --- without the UI ---------------------------------------------------------------------------

WITHOUT_UI = textwrap.dedent("""
    import json
    import sys

    # As if the UI shell weren't installed.
    sys.modules["moxi_ui"] = None

    import moxi_usage.api
    import moxi_usage.ceiling
    import moxi_usage.cli
    import moxi_usage.doctor
    import moxi_usage.guards
    import moxi_usage.listeners
    import moxi_usage.mark
    import moxi_usage.module
    from moxi_dev.contract import check

    code = moxi_usage.cli.main(["prices", "--json"], prog="moxi usage")
    loaded = sorted(name for name in sys.modules
                    if name in ("moxi_usage.page", "moxi_usage.pagehandlers")
                    or name.startswith("moxi_ui."))
    try:
        import moxi_usage.page
    except ImportError as err:
        refused = str(err)
    else:
        refused = None
    findings = [str(finding) for finding in check(sys.argv[1])]
    print(json.dumps({"code": code, "loaded": loaded, "refused": refused,
                      "findings": findings}))
""")


def test_usage_works_without_the_ui(tmp_path):
    done = subprocess.run([sys.executable, "-P", "-c", WITHOUT_UI, str(ROOT)], cwd=tmp_path,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["code"] == 0
    assert out["loaded"] == []
    assert out["refused"].startswith("usage's page needs the ui module")
    assert out["findings"] == []


def test_the_page_states_its_group_and_order_among_the_pages():
    from moxi_usage import module

    page_decl = module.COMPONENTS["page"]
    assert (page_decl["group"], page_decl["order"]) == ("daily", 30)
