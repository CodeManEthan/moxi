"""The gateway's request path in process, from `watch` to the router: redaction of reads,
of the proxy's errors and of the push channel's events; the gateway's header policy; the
audit row of each request and each gate's refusal; the proxy headers stripped."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import pytest
from moxi_ui.loopback.api import Field, Out, Page, Route, export, gateway, guard

from gateway_kit import HOST, Authenticator, Phone
from moxi_ui import page as shell_page
from moxi_ui.gateway import Parts
from moxi_ui.gateway import audit as audit_mod
from moxi_ui.gateway.access import OPEN_PATHS, PAGES
from moxi_ui.gateway.acts import Acts
from moxi_ui.gateway.mount import Mount
from moxi_ui.gateway.devices import Devices, devices_path
from moxi_ui.gateway.router import (ICONS, PHONE_PATH, REFUSED_HEADER, GatewayRouter, mark,
                                    strip, watch)
from moxi_ui.gateway.shapes import handle, redact_value, scrub
from moxi_ui.proxy import UpstreamError
from moxi_ui.push import Push
from moxi_ui.router import fallback, worker_layer
from test_push import FakeClient, FakeStarters, Reader, ask

KEY = b"q" * 32
LOG = "/var/lib/someone/shell.log"
ROWS = Route("/api/rows", "read", "pkg.mod:rows", gateway=True,
             returns={"rows": Out("list", items=Out("table", items={
                 "name": Out("string"), "log": Out("string", mark="path"),
                 "secret": Out("string", mark="redact", nullable=True),
                 "inner": Out("table", items={"where": Out("string", mark="path"),
                                              "n": Out("int")})})),
                      "note": Out("string")})
DESK = Route("/api/desk", "read", "pkg.mod:desk", returns={"x": Out("int")})
STATUS = Route("/api/job", "read", "pkg.mod:job", gateway=True,
               query={"job": Field("string")}, returns={"state": Out("string")})
ACT = Route("/api/go", "act", "pkg.mod:go", gateway=True, confirmed=True, status="/api/job",
            returns={}, body={"name": Field("string")})
STREAM = Route("/api/events", "read", "pkg.mod:events", gateway=True, stream=True,
               topics={"rows": Out("table", items={"log": Out("string", mark="path"),
                                                   "n": Out("int")})})
PLAIN_STREAM = Route("/api/events", "read", "pkg.mod:events", stream=True,
                     topics={"x": Out("table", items={"n": Out("int")})})
PLAIN_READ = Route("/api/read", "read", "pkg.mod:read", returns={"n": Out("int")})
MOUNTS = {"fixture": export(Page(routes=(ROWS, DESK, STATUS, ACT, STREAM))),
          "plain": export(Page(routes=(PLAIN_READ, PLAIN_STREAM))),
          "ui": export(shell_page.PAGE)}
FILES = {"manifest.json": b"{}", "sw.js": b"// worker", "offline.html": b"<!doctype html>",
         "icon-192.png": b"\x89PNG", "icon-512.png": b"\x89PNG", "client.js": b"// client",
         "theme.css": b":root{}"}
JSON = [(b"content-type", b"application/json")]
FIXTURE_POLICY = b"default-src 'none'; frame-ancestors 'none'"


class Response:
    def __init__(self, status: int, headers: list, body: bytes):
        self.status, self.headers, self.body = status, headers, body

    async def chunks(self):
        yield self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None


class Reads:
    """The proxy's client for module reads, played: `answers[target]` is `(status,
    headers, body)` or an exception to raise. Records each request."""

    def __init__(self):
        self.answers: dict[str, Any] = {}
        self.sent: list[tuple[str, str, list]] = []

    async def request(self, module, method, target, *, headers=(), **kw):
        self.sent.append((module, target, list(headers)))
        answer = self.answers[target]
        if isinstance(answer, BaseException):
            raise answer
        return Response(*answer)


class Gate:
    """The gateway's request path as the shell builds it, behind a paired phone:
    `watch(strip(guard(mark(Access.layer(GatewayRouter)))))`, on a gateway profile."""

    def __init__(self, tmp_path: Path, *, mounted: bool = True):
        self.phone = Phone(tmp_path)
        access = self.phone.access
        access.open_paths = OPEN_PATHS | ICONS
        self.state_dir = self.phone.state_dir
        self.writer = audit_mod.Audit(self.state_dir)
        self.mount = (Mount(mounted=True, reason=None) if mounted
                      else Mount(mounted=False, reason="tcp"))
        self.reads = Reads()
        self.push = Push(FakeStarters([{"module": "fixture", "state": "up", "log": LOG}]),
                         mounts=MOUNTS, client=FakeClient())
        self.page_answer: tuple[int, list, bytes] = (200, JSON, b"{}")
        self.acts = Acts(mounts=lambda: MOUNTS, on_mounted=lambda: self.mount.mounted,
                         client=self.reads, audit=self.writer, key=lambda: KEY,
                         device_of=access.device_of)
        self.router = GatewayRouter(access, mounts=lambda: MOUNTS,
                                    table=lambda: self.profile.table, mount=lambda: self.mount,
                                    page=self.own_page, push=self.push, starters=None,
                                    acts=self.acts, key=lambda: KEY, files=FILES.get)
        self.router.client = self.reads
        parts = access.parts(Parts(table=self.router.build, router=self.router,
                                   fallback=fallback))
        parts.router = mark(parts.router)
        self.profile = gateway(parts.table(self.mount), session=parts.session, host=HOST,
                               port=443, fallback=parts.fallback)
        self.phone.profile = self.profile
        self.phone.app = worker_layer(watch(guard(parts.router, lambda: self.profile),
                                            lambda: self.profile, self.writer,
                                            device_of=access.device_of))

    async def own_page(self, scope, receive, send):
        status, headers, body = self.page_answer
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})

    def paired(self) -> Gate:
        assert self.phone.pair(Authenticator()).status == 200
        return self

    def get(self, path: str, **kw):
        return self.phone.request("GET", path, **kw)

    def rows(self) -> list[dict]:
        self.writer.close()
        return list(audit_mod.read_rows(self.state_dir))


def gateway_policy(answer) -> bool:
    (policy,) = answer.header("content-security-policy")
    return "manifest-src 'self'" in policy and "worker-src 'self'" in policy


def _rows_body(value: dict) -> tuple[int, list, bytes]:
    return 200, [*JSON, (b"content-security-policy", FIXTURE_POLICY)], json.dumps(value).encode()


VALUE = {"rows": [{"name": "/plain/text", "log": "/var/lib/someone/a.log", "secret": "s3",
                   "inner": {"where": "/var/lib/someone/b/", "n": 4}}], "note": "kept"}


def test_a_gateway_read_has_its_marked_values_changed_and_nothing_else(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/rows?x=1"] = _rows_body(VALUE)
    answer = gate.get("/m/fixture/api/rows?x=1")
    assert answer.status == 200
    got = answer.json()
    row = got["rows"][0]
    assert row["name"] == "/plain/text" and got["note"] == "kept" and row["inner"]["n"] == 4
    assert row["secret"] is None
    assert row["log"] == handle("/var/lib/someone/a.log", KEY)
    assert row["inner"]["where"] == handle("/var/lib/someone/b/", KEY)
    assert answer.header("content-length") == [str(len(answer.body))]
    assert answer.header("content-security-policy") == [FIXTURE_POLICY.decode()]
    again = gate.get("/m/fixture/api/rows?x=1").json()
    assert again == got, "a handle is the same on every read"
    assert b"someone" not in answer.body


@pytest.mark.parametrize(("text", "sent"), [
    ("/home/someone/code/proj-b", "proj-b"),
    ("hooks /home/someone/code/proj-b", "hooks proj-b"),
    ("hooks ~/code/proj-b", "hooks proj-b"),
    ("guard", "guard"),
    ("", ""),
    ("git push", "git push"),
    # A drive letter with its separator starts a path; either separator goes on.
    ("hooks C:\\Users\\someone\\x", "hooks x"),
    ("hooks c:/Users/someone/x", "hooks x"),
    ("root=D:\\work\\app", "root=app"),
    ("C:/Users\\someone/x", "x"),
    # UNC, rooted, long and WSL forms.
    ("hooks \\\\server\\share\\x", "hooks x"),
    ("hooks \\work\\x", "hooks x"),
    ("hooks \\\\?\\C:\\Users\\someone\\x", "hooks x"),
    ("hooks \\\\wsl$\\Ubuntu\\home\\someone\\x", "hooks x"),
    ("hooks \\\\server\\share", "hooks share"),
    # A folder name may hold spaces: the path runs through the last later word that
    # holds a separator, else to the end of its own word.
    ("hooks C:\\Users\\Ann Lee\\repo", "hooks repo"),
    ("hooks C:\\Users\\Ann B Lee\\repo", "hooks repo"),
    ("repo C:\\Users\\Ann B Lee\\x project add", "repo x project add"),
    ("hooks /home/someone/My Projects/x", "hooks x"),
    ("hooks /home/ann/My Big Projects/x", "hooks x"),
    ("hooks /Users/someone/Library/Application Support/x", "hooks x"),
    ("hooks C:\\Program Files\\x is dirty", "hooks x is dirty"),
    ("hooks C:\\Program Files (x86)\\Git\\x", "hooks x"),
    ("hooks C:\\Users\\someone\\My ~Stuff\\x", "hooks x"),
    ("hooks C:\\Users\\Ann Lee", "hooks Ann Lee"),
    # A path, then plain words.
    ("hooks /home/someone/x is dirty", "hooks x is dirty"),
    ("spec /home/someone/a nightly", "spec a nightly"),
    ("hooks /a/x then ~", "hooks x then ~"),
    # A path starts after any character but a letter, a digit, _, . or -.
    ('hooks "C:\\x\\y"', 'hooks "y"'),
    ('hooks "/home/someone/x"', 'hooks "x"'),
    ("hooks (/srv/x)", "hooks (x)"),
    ("hooks (/home/someone/x)", "hooks (x)"),
    ('hooks "C:\\Users\\Ann Lee\\x"', 'hooks "x"'),
    ("hooks '/srv/x',", "hooks 'x',"),
    ("hooks root=/home/someone/x", "hooks root=x"),
    ("run:/x", "run:x"),
    ("key=/x", "key=x"),
    ("start list: run:/home/someone/bin/ctx", "start list: run:ctx"),
    ("start list: run:~/bin/ctx", "start list: run:ctx"),
    ("hooks key=~someone", "hooks key=~"),
    ("run:/", "run:/"),
    # A trailing separator is dropped first; a root sends itself and a home sends ~.
    ("C:\\x\\", "x"),
    ("hooks /home/someone/code/proj-b/", "hooks proj-b"),
    ("/", "/"),
    ("\\", "\\"),
    ("C:\\", "C:\\"),
    ("~", "~"),
    ("~someone", "~"),
    ("hooks ~someone", "hooks ~"),
    ("hooks ~", "hooks ~"),
    ("hooks /", "hooks /"),
    ("hooks //", "hooks /"),
    ("hooks ~/", "hooks ~"),
    ("hooks ~someone/code/x", "hooks x"),
    # Every word up to the last one holding a separator goes with the path.
    ("hooks /a/x /b/y", "hooks y"),
    ("hooks /a/x and /b/y", "hooks y"),
    ("a\t/srv/x\n/srv/y", "a\ty"),
    ("from /srv/a to ~/b/c", "from c"),
    ("hooks /x code/y", "hooks y"),
    ("hooks /srv/x and/or more", "hooks or more"),
    ("Should the hook at ~/.claude/hooks/x.py read/write the cache?",
     "Should the hook at write the cache?"),
    ("hooks /a/x C:foo\\bar", "hooks bar"),
    # Edges of the start rule.
    ("lag ~5s", "lag ~"),
    ("hooks https://example.com/a/b", "hooks https:b"),
    ("hooks file:///C:/Users/ann/x", "hooks file:x"),
    ("hooks ${HOME}/x", "hooks ${HOME}x"),
    ("hooks C:foo\\bar", "hooks C:foo\\bar"),
    # Relative paths, variables and plain words are sent as they are.
    ("code/proj-b", "code/proj-b"),
    ("hooks code/proj-b", "hooks code/proj-b"),
    ("hooks ../proj-b", "hooks ../proj-b"),
    ("..\\proj-b", "..\\proj-b"),
    ("hooks $HOME/x", "hooks $HOME/x"),
    ("a/b", "a/b"),
    ("a\\b", "a\\b"),
    ("hooks é/x", "hooks é/x"),
    ("hooks Users\\ann\\x", "hooks Users\\ann\\x"),
    ("extension ui tunnel", "extension ui tunnel"),
    ("project:alpha", "project:alpha"),
])
def test_scrub_cuts_each_host_path_to_its_last_component(text: str, sent: str) -> None:
    assert scrub(text) == sent


def test_a_scrubbed_value_is_its_text_scrubbed_and_anything_else_passes_as_it_is() -> None:
    out = {"type": "string", "mark": "scrub", "nullable": True, "items": None}
    assert redact_value("hooks /home/someone/x", out, KEY) == "hooks x"
    for value in (None, 4, True, ["/home/someone/x"], {"a": "/home/someone/x"}):
        assert redact_value(value, out, KEY) == value
    rows = {"type": "list", "mark": None, "nullable": False, "items": {
        "type": "table", "mark": None, "nullable": False, "items": {"name": out}}}
    assert redact_value([{"name": "/srv/a"}, {"name": "b"}], rows, KEY) == [
        {"name": "a"}, {"name": "b"}]


def test_a_table_with_data_keys_redacts_each_value_by_its_one_shape() -> None:
    out = {"type": "table", "mark": None, "nullable": False,
           "items": {"type": "string", "mark": "path", "nullable": False,
                     "items": None}}
    assert redact_value({"first": "/srv/a", "second": "/srv/b"}, out, KEY) == {
        "first": handle("/srv/a", KEY), "second": handle("/srv/b", KEY)}


def test_a_read_that_isnt_json_or_is_too_large_is_a_502_and_errors_pass_as_sent(
        tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/rows"] = (200, [(b"content-type", b"text/plain")], b"plain text")
    answer = gate.get("/m/fixture/api/rows")
    assert answer.status == 502 and answer.body == b"" and gateway_policy(answer)
    gate.reads.answers["/api/rows"] = (200, JSON, b'"' + b"x" * (1 << 20) + b'"')
    assert gate.get("/m/fixture/api/rows").status == 502
    for status in (409, 422, 503):
        body = json.dumps({"refused": "busy", "log": "/var/lib/someone/a.log"}).encode()
        gate.reads.answers["/api/rows"] = (status, JSON, body)
        answer = gate.get("/m/fixture/api/rows")
        assert (answer.status, answer.body) == (status, body)
    codes = [row["kind"] for row in gate.rows() if row["kind"] in audit_mod.CODES]
    assert codes == ["upstream", "upstream"]


def test_the_proxys_502_answers_with_its_log_as_a_handle(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/rows"] = UpstreamError(
        502, {"error": "start", "module": "fixture", "exit": 1, "log": LOG})
    answer = gate.get("/m/fixture/api/rows")
    assert answer.status == 502 and gateway_policy(answer)
    assert answer.json() == {"error": "start", "module": "fixture", "exit": 1,
                             "log": handle(LOG, KEY)}


def test_a_module_files_proxy_502_is_redacted_and_carries_the_gateway_policy(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(MOUNTS, "fixture", {**MOUNTS["fixture"], "assets": ["app.js"]})
    gate = Gate(tmp_path).paired()
    failing = Reads()
    failing.answers["/app.js"] = UpstreamError(
        502, {"error": "start", "module": "fixture", "exit": 1, "log": LOG})
    gate.router.proxy.client = failing
    answer = gate.get("/m/fixture/app.js")
    assert answer.status == 502 and gateway_policy(answer)
    assert answer.json() == {"error": "start", "module": "fixture", "exit": 1,
                             "log": handle(LOG, KEY)}
    assert LOG.encode() not in answer.body
    # The module's own file still passes with the headers its server set.
    failing.answers["/app.js"] = (200, [(b"content-type", b"text/javascript"),
                                        (b"content-security-policy", FIXTURE_POLICY)], b"//")
    served = gate.get("/m/fixture/app.js")
    assert served.status == 200 and served.body == b"//"
    assert served.header("content-security-policy") == [FIXTURE_POLICY.decode()]


def test_the_shells_own_read_is_redacted_and_its_desk_routes_are_unreached(
        tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.page_answer = (200, JSON, json.dumps(
        {"at": "now", "error": "/var/lib/someone/broken", "contracts": [1],
         "modules": []}).encode())
    answer = gate.get("/m/ui/api/modules")
    assert answer.status == 200
    assert answer.json() == {"at": "now", "error": None, "contracts": [1], "modules": []}
    for path in ("/m/ui/api/servers", "/m/ui/api/doctor", "/m/fixture/api/desk",
                 "/m/fixture/api/events", "/m/plain/api/read", "/m/fixture/api/go"):
        assert gate.get(path).status == 404, path
    assert gate.reads.sent == []


#: A kept doctor run whose rows name paths: repo names a row by its repository's root.
KEPT = {"at": "2026-11-15T08:00:00Z", "running": False, "error": "/var/lib/someone/doctor.log",
        "rows": [{"module": "repo", "name": "hooks /var/lib/someone/code/proj-b",
                  "state": "warn", "detail": "/var/lib/someone/code/proj-b has no hooks",
                  "fix": "moxi repo git-hooks add /var/lib/someone/code/proj-b"},
                 {"module": "turns", "name": "guard", "state": "fail",
                  "detail": "A guard could not check a call", "fix": None},
                 {"module": "repo", "name": "spec ~/code/proj-c nightly", "state": "ok",
                  "detail": "last commit at 08:00", "fix": None},
                 {"module": "turns", "name": "start list: run:/var/lib/someone/bin/ctx",
                  "state": "warn", "detail": "not a program", "fix": None},
                 {"module": "ui", "name": "gateway", "state": "off",
                  "detail": "gateway.enabled is off", "fix": None, "needs": "ui[gateway]"}]}
#: What the phone gets of `KEPT`: a row's `needs` goes as sent.
KEPT_ON_THE_PHONE = {**KEPT, "error": None, "rows": [
    {"module": "repo", "name": "hooks proj-b", "state": "warn", "detail": None, "fix": None},
    {"module": "turns", "name": "guard", "state": "fail", "detail": None, "fix": None},
    {"module": "repo", "name": "spec proj-c nightly", "state": "ok", "detail": None,
     "fix": None},
    {"module": "turns", "name": "start list: run:ctx", "state": "warn", "detail": None,
     "fix": None},
    {"module": "ui", "name": "gateway", "state": "off", "detail": None, "fix": None,
     "needs": "ui[gateway]"}]}


def test_the_phones_checks_send_each_name_scrubbed_and_no_text_of_the_checks_own(
        tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.page_answer = (200, JSON, json.dumps(KEPT).encode())
    answer = gate.get("/m/ui/api/checks")
    assert answer.status == 200
    assert answer.json() == KEPT_ON_THE_PHONE
    assert b"someone" not in answer.body


def test_the_phones_ui_checks_topic_sends_each_name_scrubbed() -> None:
    async def body():
        push = Push(FakeStarters([]), mounts=MOUNTS, client=FakeClient())
        push.publish("checks", KEPT)
        desk = Reader(push, ask("ui.checks")).start()
        phone = Reader(push.gateway_app(lambda: KEY), ask("ui.checks")).start()
        assert (await _seen(desk, "ui.checks"))["ui.checks"] == KEPT
        assert (await _seen(phone, "ui.checks"))["ui.checks"] == KEPT_ON_THE_PHONE
        for reader in (desk, phone):
            reader.leave()
            await reader.task
        await push.aclose()

    asyncio.run(asyncio.wait_for(body(), 30))


#: A kept doctor run whose rows name Windows paths: a drive letter through a folder name
#: with a space in it, and a UNC share. The forms are the same on every system.
KEPT_WINDOWS = {"at": "2026-11-15T08:00:00Z", "running": False,
                "error": "C:\\Users\\someone\\doctor.log",
                "rows": [{"module": "repo", "name": "hooks C:\\Users\\someone\\My Code\\proj-b",
                          "state": "warn",
                          "detail": "C:\\Users\\someone\\My Code\\proj-b has no hooks",
                          "fix": None},
                         {"module": "repo", "name": "spec \\\\server\\someone\\proj-c nightly",
                          "state": "ok", "detail": None, "fix": None}]}
#: What the phone gets of `KEPT_WINDOWS`.
KEPT_WINDOWS_ON_THE_PHONE = {**KEPT_WINDOWS, "error": None, "rows": [
    {"module": "repo", "name": "hooks proj-b", "state": "warn", "detail": None, "fix": None},
    {"module": "repo", "name": "spec proj-c nightly", "state": "ok", "detail": None,
     "fix": None}]}


def test_the_phones_checks_cut_a_windows_path_in_a_name(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.page_answer = (200, JSON, json.dumps(KEPT_WINDOWS).encode())
    answer = gate.get("/m/ui/api/checks")
    assert answer.status == 200
    assert answer.json() == KEPT_WINDOWS_ON_THE_PHONE
    for word in (b"someone", b"Users", b"server", b"Code"):
        assert word not in answer.body, word


def test_the_phones_ui_checks_topic_cuts_a_windows_path_in_a_name() -> None:
    async def body():
        push = Push(FakeStarters([]), mounts=MOUNTS, client=FakeClient())
        push.publish("checks", KEPT_WINDOWS)
        desk = Reader(push, ask("ui.checks")).start()
        phone = Reader(push.gateway_app(lambda: KEY), ask("ui.checks")).start()
        assert (await _seen(desk, "ui.checks"))["ui.checks"] == KEPT_WINDOWS
        assert (await _seen(phone, "ui.checks"))["ui.checks"] == KEPT_WINDOWS_ON_THE_PHONE
        for reader in (desk, phone):
            reader.leave()
            await reader.task
        await push.aclose()

    asyncio.run(asyncio.wait_for(body(), 30))


def test_every_answer_the_router_builds_carries_the_gateway_policy(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    document = gate.get("/", navigate=True)
    assert document.status == 200 and gateway_policy(document)
    assert b'data-gateway="on"' in document.body and b'data-gateway-acts="on"' in document.body
    assert b'<link rel="manifest" href="/manifest.webmanifest">' in document.body
    for path in (*PAGES, "/manifest.webmanifest", "/sw.js", "/offline", "/icon-192.png",
                 "/m/ui/client.js", "/m/ui/theme.css", "/gw/phone"):
        answer = gate.get(path)
        assert answer.status == 200 and gateway_policy(answer), path
    worker = gate.get("/any/other.js", headers=(("service-worker", "script"),))
    assert worker.status == 200 and worker.body == FILES["sw.js"] and gateway_policy(worker)
    assert gate.phone.request("POST", "/gw/act/prepare",
                              {"module": "fixture", "path": "/api/go",
                               "body": {"name": "a"}}).status == 200
    state = gate.get("/gw/act/state?act=" + "A" * 43)
    assert state.status == 404 and gateway_policy(state)
    pushed = gate.get("/m/ui/api/push?topics=ui.modules")
    assert pushed.status == 200 and gateway_policy(pushed)
    assert pushed.header("content-type") == ["text/event-stream"]
    gate.reads.answers["/api/rows"] = UpstreamError(502, {"error": "unreachable",
                                                          "module": "fixture", "log": LOG})
    assert gateway_policy(gate.get("/m/fixture/api/rows"))

    refused = gate.phone.request("GET", "/m/fixture/api/rows",
                                 headers=(("host", "other.example.test"),))
    assert refused.status in (403, 404)
    (policy,) = refused.header("content-security-policy")
    assert "manifest-src" not in policy


# --- the phone's name -------------------------------------------------------------------


@pytest.mark.parametrize("acts", ["on", "off"])
@pytest.mark.parametrize("name", ["Pixel", "Zoë's téléphone 📱"])
def test_the_phone_reads_its_own_name_whether_or_not_the_acts_mount(
        tmp_path: Path, acts: str, name: str) -> None:
    gate = Gate(tmp_path, mounted=acts == "on")
    assert gate.phone.pair(None, name=name).status == 200
    entry = gate.profile.table.find("GET", PHONE_PATH)
    assert entry is not None and entry.kind == "read"
    answer = gate.get("/gw/phone")
    assert answer.status == 200 and answer.json() == {"name": name}
    assert gateway_policy(answer) and answer.header("cache-control") == ["no-store"]
    assert answer.header("content-type") == ["application/json"]
    (row,) = [row for row in gate.rows() if row.get("path") == "/gw/phone"]
    assert (row["kind"], row["status"], row["module"]) == ("request", 200, None)
    assert row["device"] == Devices.of(gate.state_dir).all()[0].id
    assert name not in json.dumps(gate.rows(), ensure_ascii=False)


def test_each_phone_reads_its_own_name(tmp_path: Path) -> None:
    gate = Gate(tmp_path)
    gate.phone.pair(None, name="first")
    first = (gate.phone.cookie, gate.phone.key)
    gate.phone.pair(None, name="second")
    assert gate.get("/gw/phone").json() == {"name": "second"}
    gate.phone.cookie, gate.phone.key = first
    assert gate.get("/gw/phone").json() == {"name": "first"}


def test_the_phones_name_needs_the_cookie_and_the_key(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    for cookie, key in ((True, False), (False, True), (False, False)):
        answer = gate.get("/gw/phone", cookie=cookie, key=key)
        assert answer.status == 403 and answer.body == b"", (cookie, key)
    assert gate.phone.request("POST", "/gw/phone", {}).status == 404
    codes = [row["kind"] for row in gate.rows() if row.get("path") == "/gw/phone"]
    assert codes == ["credential", "credential", "credential", "route"]


def test_a_device_that_is_gone_gets_a_403_for_its_name(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    (device,) = Devices.of(gate.state_dir).all()
    # Another process revokes it; until the tick ends the session, the read is routed.
    assert Devices.of(gate.state_dir).revoke(device.id)
    answer = gate.get("/gw/phone")
    assert answer.status == 403 and answer.body == b"" and gateway_policy(answer)
    (row,) = [row for row in gate.rows() if row.get("path") == "/gw/phone"]
    assert (row["kind"], row["status"], row["device"]) == ("request", 403, device.id)


def test_a_phone_is_told_its_name_cant_be_read_while_the_device_file_cant_be(
        tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    path = devices_path(gate.state_dir)
    good = path.read_bytes()
    path.write_bytes(good[:-3])
    answer = gate.get("/gw/phone")
    assert answer.status == 503 and answer.body == b"" and gateway_policy(answer)
    path.write_bytes(good)
    assert gate.get("/gw/phone").json() == {"name": "Pixel"}


def test_a_stale_device_still_reads_its_name_until_its_session_ends(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    assert Devices.of(gate.state_dir).stale_of(HOST, "cloudflare")
    assert gate.get("/gw/phone").json() == {"name": "Pixel"}
    gate.phone.access.tick()
    assert gate.get("/gw/phone").status == 403


# --- the marked refusal -----------------------------------------------------------------

MARK = REFUSED_HEADER.decode()
REFUSED = (b"Moxi-Refused", b"session")


def test_the_client_reads_the_mark_by_the_routers_name() -> None:
    # The name is the router's own; the client spells it out, so the two are tied here.
    web = Path(__file__).resolve().parents[1] / "web"
    source = (web / "src" / "push.ts").read_text(encoding="utf-8")
    spelled = re.findall(r'export const REFUSED_HEADER = "([^"]+)";', source)
    assert spelled == [REFUSED[0].decode()]
    assert spelled[0].lower().encode() == REFUSED_HEADER
    assert re.search(r'=== "(\w+)"', source[source.index("export function refusalMarked"):]).group(1) \
        == REFUSED[1].decode()
    built = (Path(__file__).resolve().parents[1] / "src" / "moxi_ui" / "web" / "client.js").read_text(encoding="utf-8")
    assert f'"{spelled[0]}"' in built


def test_the_checks_refusal_of_a_session_carries_the_mark(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/rows"] = _rows_body(VALUE)
    assert gate.get("/m/fixture/api/rows").header(MARK) == []
    refused = {
        "a read with no cookie": gate.get("/m/fixture/api/rows", cookie=False),
        "a read with no key": gate.get("/m/fixture/api/rows", key=False),
        "a file with no cookie": gate.get("/m/ui/client.js", cookie=False),
        "the push stream with no cookie": gate.get("/m/ui/api/push?topics=ui.modules",
                                                  cookie=False),
        "the push stream with no key": gate.get("/m/ui/api/push?topics=ui.modules", key=False),
        "the phone's name with no key": gate.get("/gw/phone", key=False),
        "an act with no cookie": gate.phone.request(
            "POST", "/gw/act/prepare", {"module": "fixture", "path": "/api/go",
                                        "body": {"name": "a"}}, cookie=False),
        "a sign-out with no session": gate.phone.request("POST", "/api/signout", cookie=False),
    }
    for what, answer in refused.items():
        assert answer.status == 403 and answer.body == b"", what
        assert answer.header(MARK) == ["session"], what
    assert gate.reads.sent == [("fixture", "/api/rows", gate.reads.sent[0][2])]


@pytest.mark.parametrize("ending", ["revoke", "sign-out", "stale", "idle"])
def test_a_session_that_ended_gets_the_mark_however_it_ended(tmp_path: Path, ending: str) -> None:
    gate = Gate(tmp_path).paired()
    access = gate.phone.access
    if ending == "revoke":
        assert access.revoke(Devices.of(gate.state_dir).all()[0].id)
    elif ending == "sign-out":
        cookie, key = gate.phone.cookie, gate.phone.key
        assert gate.phone.request("POST", "/api/signout").status == 200
        gate.phone.cookie, gate.phone.key = cookie, key
    elif ending == "stale":
        access.mark_stale(gate.phone.kept)
        access.tick()
    else:
        gate.phone.clock.now += 12 * 3600
    for path in ("/m/fixture/api/rows", "/gw/phone", "/m/ui/api/push?topics=ui.modules"):
        answer = gate.get(path)
        assert answer.status == 403 and answer.header(MARK) == ["session"], path


def test_no_other_gates_refusal_carries_the_mark(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    refused = {
        "host": gate.phone.request("GET", "/m/fixture/api/rows",
                                   headers=(("host", "other.example.test"),)),
        "options": gate.phone.request("OPTIONS", "/m/fixture/api/rows"),
        "origin": gate.phone.request("POST", "/gw/act/prepare", {}, origin="https://evil.test"),
        "route": gate.get("/m/fixture/api/desk"),
        "content-type": gate.phone.request(
            "POST", "/gw/act/prepare", {}, headers=(("content-type", "text/plain"),)),
    }
    for code, answer in refused.items():
        assert answer.status in (403, 404) and answer.header(MARK) == [], code
    # Without a session too: an earlier gate's refusal says nothing of the session.
    for code, answer in {
        "host": gate.phone.request("GET", "/m/fixture/api/rows", cookie=False,
                                   headers=(("host", "other.example.test"),)),
        "options": gate.phone.request("OPTIONS", "/m/fixture/api/rows", cookie=False),
        "origin": gate.phone.request("POST", "/gw/act/prepare", {}, cookie=False,
                                     origin="https://evil.test"),
    }.items():
        assert answer.status == 403 and answer.header(MARK) == [], code
    kinds = [row["kind"] for row in gate.rows() if "gate" in row]
    assert sorted(set(kinds)) == ["content-type", "host", "options", "origin", "route"]


def test_the_router_takes_the_mark_out_of_every_answer_it_sends(tmp_path: Path,
                                                                 monkeypatch: pytest.MonkeyPatch
                                                                 ) -> None:
    monkeypatch.setitem(MOUNTS, "fixture", {**MOUNTS["fixture"], "assets": ["app.js"]})
    gate = Gate(tmp_path).paired()
    # A module's read, refused or not, that sets the header itself.
    for status in (403, 200):
        gate.reads.answers["/api/rows"] = (status, [*JSON, REFUSED, (b"x-kept", b"1")],
                                           json.dumps(VALUE).encode())
        answer = gate.get("/m/fixture/api/rows")
        assert answer.status == status and answer.header(MARK) == [], status
        assert answer.header("x-kept") == ["1"]
    # A module's file, by the proxy.
    files = Reads()
    files.answers["/app.js"] = (403, [REFUSED, (b"MOXI-REFUSED", b"session")], b"")
    gate.router.proxy.client = files
    answer = gate.get("/m/fixture/app.js")
    assert answer.status == 403 and answer.header(MARK) == []
    # The shell's own page.
    gate.page_answer = (403, [*JSON, REFUSED], b"{}")
    answer = gate.get("/m/ui/api/modules")
    assert answer.status == 403 and answer.header(MARK) == []
    # The router's own refusals: a device that is gone, and an act it turns down.
    assert Devices.of(gate.state_dir).revoke(Devices.of(gate.state_dir).all()[0].id)
    gone = gate.get("/gw/phone")
    assert gone.status == 403 and gone.header(MARK) == []
    act = gate.phone.request("POST", "/gw/act/prepare",
                             {"module": "fixture", "path": "/api/nope", "body": {}})
    assert act.status >= 400 and act.header(MARK) == []
    # Once the tick ends the session, the check refuses it, marked.
    gate.phone.access.tick()
    assert gate.get("/gw/phone").header(MARK) == ["session"]


def test_no_sign_in_answer_carries_the_mark(tmp_path: Path) -> None:
    gate = Gate(tmp_path)
    authenticator = Authenticator()
    assert gate.phone.pair(authenticator, keep=False).header(MARK) == []
    unknown = gate.phone.sign_in(Authenticator())
    assert unknown.status == 403 and unknown.header(MARK) == []
    assert gate.phone.access.revoke(Devices.of(gate.state_dir).all()[0].id)
    removed = gate.phone.sign_in(authenticator)
    assert removed.json() == {"reason": "removed"} and removed.header(MARK) == []
    spent = gate.phone.request("POST", "/api/pair/begin", {"code": "c", "name": "Pixel"})
    assert spent.status == 403 and spent.header(MARK) == []


def test_a_navigation_without_a_session_is_sent_to_sign_in(tmp_path: Path) -> None:
    gate = Gate(tmp_path)
    answer = gate.get("/", navigate=True)
    assert answer.status == 303 and answer.header("location")[0].startswith("/signin?n=")
    assert gate.get("/icon-512.png").status == 200, "the icons are open before sign-in"


def test_with_the_acts_unmounted_the_act_paths_are_404s_with_code_route(tmp_path: Path) -> None:
    gate = Gate(tmp_path, mounted=False).paired()
    assert gate.profile.table.find("POST", "/gw/act/prepare") is None
    document = gate.get("/", navigate=True)
    assert b'data-gateway-acts="off"' in document.body
    assert b'data-gateway-reason="tcp"' in document.body
    for method, path in (("POST", "/gw/act/prepare"), ("POST", "/gw/act/commit"),
                         ("GET", "/gw/act/state?act=" + "A" * 43)):
        body = {"act": "A" * 43} if method == "POST" else None
        assert gate.phone.request(method, path, body).status == 404, path
    assert gate.reads.sent == []
    refusals = [row for row in gate.rows() if row["kind"] == "route"]
    assert len(refusals) == 3 and {row["gate"] for row in refusals} == {5}


def test_each_request_writes_its_row_and_each_gate_its_refusal_code(tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/rows"] = _rows_body(VALUE)
    signed_in = gate.get("/m/fixture/api/rows")
    assert signed_in.status == 200
    statuses = {
        "host": gate.phone.request("GET", "/m/fixture/api/rows",
                                   headers=(("host", "other.example.test"),)).status,
        "options": gate.phone.request("OPTIONS", "/m/fixture/api/rows").status,
        "origin": gate.phone.request("POST", "/gw/act/prepare", {}, origin="https://evil.test"
                                     ).status,
        "credential": gate.phone.request("GET", "/m/fixture/api/rows", cookie=False).status,
        "route": gate.get("/m/fixture/api/desk").status,
        "content-type": gate.phone.request(
            "POST", "/gw/act/prepare", {}, headers=(("content-type", "text/plain"),)).status,
    }
    assert all(status in (403, 404) for status in statuses.values()), statuses
    rows = gate.rows()
    by_kind: dict[str, list[dict]] = {}
    for row in rows:
        by_kind.setdefault(row["kind"], []).append(row)
    gates = {"host": 1, "options": 2, "origin": 3, "credential": 4, "route": 5,
             "content-type": 5}
    for code, number in gates.items():
        assert [row.get("gate") for row in by_kind.get(code, [])] == [number], code
    (read,) = [row for row in by_kind["request"] if row["path"] == "/m/fixture/api/rows"]
    assert read["status"] == 200 and read["module"] == "fixture" and read["device"]
    assert read["session"] == gate.phone.access.store.use(
        [gate.phone.cookie], gate.phone.key, need_key=True)[:12]
    assert isinstance(read["ms"], int)
    assert all(not set(row) & audit_mod.FORBIDDEN for row in rows)
    assert gate.phone.cookie not in json.dumps(rows) and gate.phone.key not in json.dumps(rows)


def test_the_proxy_headers_are_stripped_before_anything_reads_them(tmp_path: Path) -> None:
    seen: list[list] = []

    async def inner(scope, receive, send):
        seen.append(list(scope["headers"]))
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    writer = audit_mod.Audit(tmp_path)
    app = watch(mark(inner), lambda: None, writer, device_of=lambda _id: None)
    headers = [(b"host", HOST.encode()), (b"Tailscale-User-Login", b"someone@example.test"),
               (b"x-forwarded-for", b"10.0.0.1"), (b"Forwarded", b"for=10.0.0.1"),
               (b"accept", b"*/*")]

    async def send(message):
        return None

    async def receive():
        return {"type": "http.request", "body": b""}

    asyncio.run(app({"type": "http", "method": "GET", "raw_path": b"/x", "headers": headers},
                    receive, send))
    assert seen == [[(b"host", HOST.encode()), (b"accept", b"*/*")]]
    assert strip(headers) == seen[0]

    gate = Gate(tmp_path / "gate")
    answer = gate.get("/m/fixture/api/rows",
                      headers=(("tailscale-user-login", "someone@example.test"),))
    assert answer.status == 403, "a proxy's identity header admits nothing"


# --- the push channel's gateway form ----------------------------------------------------


async def _seen(reader: Reader, *wanted: str) -> dict[str, Any]:
    """Read `reader` until each of `wanted` has come, in any order: an event by its name,
    a state event as `moxi.state <module>`. The last of each."""
    got: dict[str, Any] = {}
    while not all(name in got for name in wanted):
        item = await reader.next()
        assert item is not None, f"the stream ended before {wanted}"
        name, data = item
        if name == "moxi.state":
            name = f"moxi.state {data['module']}"
        got[name] = data
    return got


def test_a_desk_and_a_phone_stream_share_one_upstream_and_only_the_phones_is_redacted() -> None:
    async def body():
        client = FakeClient()
        push = Push(FakeStarters([{"module": "fixture", "state": "up", "log": LOG}]),
                    mounts=MOUNTS, client=client)
        phone_app = push.gateway_app(lambda: KEY)
        client.publish("fixture", "rows", {"log": "/var/lib/someone/a.log", "n": 1})
        client.publish("plain", "x", {"n": 2})
        desk = Reader(push, ask("fixture.rows,plain.x")).start()
        phone = Reader(phone_app, ask("fixture.rows,plain.x,ui.servers")).start()
        on_desk = await _seen(desk, "fixture.rows", "plain.x")
        on_phone = await _seen(phone, "fixture.rows", "ui.servers", "moxi.state plain",
                               "moxi.state fixture")
        assert on_desk["fixture.rows"] == {"log": "/var/lib/someone/a.log", "n": 1}
        assert on_desk["plain.x"] == {"n": 2}
        assert on_phone["fixture.rows"] == {"log": handle("/var/lib/someone/a.log", KEY),
                                            "n": 1}
        assert on_phone["moxi.state plain"] == {"module": "plain", "state": "down",
                                                "detail": "not exported: x"}
        state = on_phone["moxi.state fixture"]
        assert set(state) == {"module", "state", "detail"} and state["module"] == "fixture"
        assert on_phone["ui.servers"]["servers"][0]["log"] == handle(LOG, KEY)
        assert [module for module, _ in client.requests].count("fixture") == 1
        assert [module for module, _ in client.requests].count("plain") == 1
        assert phone.header("content-security-policy").count("manifest-src 'self'") == 1
        assert "manifest-src" not in desk.header("content-security-policy")

        client.publish("fixture", "rows", {"log": "/var/lib/someone/c.log", "n": 3})
        assert (await phone.until("fixture.rows"))["log"] == handle("/var/lib/someone/c.log",
                                                                    KEY)
        assert (await desk.until("fixture.rows"))["log"] == "/var/lib/someone/c.log"
        assert all(item[0] != "plain.x" for item in [*phone.skipped, *phone.drained()])
        for reader in (desk, phone):
            reader.leave()
            await reader.task
        await push.aclose()

    asyncio.run(asyncio.wait_for(body(), 30))


def test_an_act_through_the_whole_path_writes_its_rows_and_a_routed_refusal_its_code(
        tmp_path: Path) -> None:
    gate = Gate(tmp_path).paired()
    gate.reads.answers["/api/go"] = (202, JSON, b'{"status":"/api/job?job=j9"}')
    prepared = gate.phone.request("POST", "/gw/act/prepare",
                                  {"module": "fixture", "path": "/api/go",
                                   "body": {"name": "a"}})
    assert prepared.status == 200
    act = prepared.json()["act"]
    committed = gate.phone.request("POST", "/gw/act/commit", {"act": act})
    assert committed.status == 202 and gateway_policy(committed)
    assert committed.json() == {"act": act, "outcome": "accepted", "status": "/api/job?job=j9"}
    (sent,) = gate.reads.sent
    assert (b"idempotency-key", act.encode()) in sent[2]
    unknown = gate.phone.request("POST", "/gw/act/commit", {"act": "C" * 43})
    assert unknown.status == 404
    rows = gate.rows()
    assert [row["kind"] for row in rows if row["kind"] in ("intent", "outcome")] == [
        "intent", "outcome"]
    commits = [row for row in rows if row["kind"] == "request" and row["path"] == "/gw/act/commit"]
    assert [row["status"] for row in commits] == [202, 404]
    (refused,) = [row for row in rows if row["kind"] == "route"]
    assert refused == {**refused, "path": "/gw/act/commit", "status": 404}
    assert "gate" not in refused, "the router refused it, not the check"


def test_the_phones_ui_modules_has_its_marked_fields_redacted() -> None:
    async def body():
        push = Push(FakeStarters([]), mounts=MOUNTS, client=FakeClient())
        broken = {"name": "beta", "state": "broken",
                  "reason": "importing its announcement failed: /var/lib/someone/beta.py",
                  "export_error": "/var/lib/someone/export", "refused": [],
                  "requires": ["comms"], "has_settings": True,
                  "optional": [{"extra": "notes", "sentence": "Adds notes.", "installed": False}]}
        value = {"at": "now", "error": "/var/lib/someone/broken", "contracts": [1],
                 "core": {"version": "0.1.12"}, "modules": [broken]}
        push.publish("modules", value)
        desk = Reader(push, ask("ui.modules")).start()
        phone = Reader(push.gateway_app(lambda: KEY), ask("ui.modules")).start()
        assert (await _seen(desk, "ui.modules"))["ui.modules"] == value
        assert (await _seen(phone, "ui.modules"))["ui.modules"] == {
            **value, "error": None,
            "modules": [{**broken, "reason": None, "export_error": None}]}
        for reader in (desk, phone):
            reader.leave()
            await reader.task
        await push.aclose()

    asyncio.run(asyncio.wait_for(body(), 30))
