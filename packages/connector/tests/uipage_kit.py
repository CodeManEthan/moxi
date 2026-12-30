"""The connector's page server in process, through loopback's strict app, over the test's
own state folder.

Loopback is reached as the page reaches it, through `moxi.modules.load`. The app runs
behind `guard` with an upstream profile, as the runner serves it, with strict projection,
so a handler that sends a key its route doesn't declare fails here.
"""

from __future__ import annotations

import asyncio
import json
from urllib.parse import urlencode

from moxi import modules

TOKEN = "T" * 43
SERVER_ID = "0123456789abcdef0123456789abcdef"
PORT = 4321

#: Seeded values no answer may carry: hashes, a client id, a code, a client secret.
SECRETS = {
    "access": "a" * 64,
    "refresh": "b" * 64,
    "retired": "c" * 64,
    "client_secret": "d" * 64,
    "client": "0f0e0d0c-0b0a-4908-8706-050403020100",
    "code": "seed-code-Zq81xv",
    "key_access": "e" * 64,
}


def loopback():
    found = modules.load("ui", interface=5)
    assert found.ok, found.reason
    return found.api.loopback


def served():
    from moxi_connector import uipage

    lb = loopback()
    inner = lb.app(uipage.PAGE, module="connector", server_id=SERVER_ID, strict=True)
    profile = lb.upstream(lb.build_table(uipage.PAGE)[0], token=TOKEN, port=PORT)
    return lb.guard(inner, lambda: profile)


def scope(path: str, query: bytes = b"") -> dict:
    return {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1", "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000), "scheme": "http", "method": "GET",
        "root_path": "", "path": path, "raw_path": path.encode("ascii"),
        "query_string": query,
        "headers": [(b"host", b"127.0.0.1:%d" % PORT), (b"x-moxi-token", TOKEN.encode())],
        "state": {},
    }


async def _get(app, path: str, query: bytes) -> tuple[int, bytes]:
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

    await app(scope(path, query), receive, send)
    return sent["status"], sent["body"]


async def _post(app, path: str, body: bytes) -> tuple[int, bytes]:
    sent = {"status": 0, "body": b""}
    asked = [False]
    where = scope(path)
    where["method"] = "POST"
    where["headers"] = [*where["headers"], (b"content-type", b"application/json"),
                        (b"content-length", str(len(body)).encode("ascii"))]

    async def receive():
        if not asked[0]:
            asked[0] = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.sleep(3600)

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] += message.get("body", b"")

    await app(where, receive, send)
    return sent["status"], sent["body"]


def post(path: str, body: dict) -> tuple[int, dict | None]:
    """One POST of `body` as JSON to `path` on a fresh app: its status and its JSON."""
    status, raw = asyncio.run(_post(served(), path, json.dumps(body).encode("utf-8")))
    return status, (json.loads(raw) if raw else None)


def get_raw(path: str, **query) -> tuple[int, bytes]:
    """One GET of `path` on a fresh app: its status and its body's bytes."""
    return asyncio.run(_get(served(), path, urlencode(query).encode("ascii")))


def get(path: str, **query) -> dict:
    """One GET of `path` on a fresh app, which must answer 200: its body."""
    status, body = get_raw(path, **query)
    assert status == 200, (status, body)
    return json.loads(body)


def seed_grants(grants: dict | None = None, clients: dict | None = None) -> None:
    """Write the grants file in the test's state folder, by default one live sign-in and
    one live key that hold every value of `SECRETS`."""
    import time

    from moxi_connector import grants as grants_mod

    now = time.time()
    if clients is None:
        clients = {SECRETS["client"]: {
            "registered": now - 100, "held": True, "secret": SECRETS["client_secret"],
            "metadata": {"client_name": "Claude", "redirect_uris": [
                f"https://claude.ai/cb?code={SECRETS['code']}"]}}}
    if grants is None:
        grants = {
            "0a0b0c0d": {"client": SECRETS["client"], "label": "desk", "resource":
                         "https://door.example.com/mcp", "kind": "sign-in", "app": "claude",
                         "identity": None, "made": now - 90, "used": now - 10,
                         "refreshed": now - 90, "access": SECRETS["access"],
                         "access_expires": now + 3000, "refresh": SECRETS["refresh"],
                         "retired": [SECRETS["retired"]], "previous": None,
                         "rotated": None, "replacement_used": False, "revoked": None,
                         "revoked_by": None},
            "1a1b1c1d": {"client": grants_mod.KEY_CLIENT, "label": None, "resource":
                         "https://door.example.com/mcp", "kind": "key", "app": None,
                         "identity": "muse", "made": now - 50, "used": None,
                         "refreshed": now - 50,
                         "tokens": {"access": SECRETS["key_access"]}},
        }
    path = grants_mod.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(grants_mod.dump({"version": 1, "clients": clients, "grants": grants}))


def log_rows(*rows: dict) -> None:
    """Append `rows` to the call log in the test's state folder, each in the day file of
    its `at` (seconds since the epoch here, written as the log writes it)."""
    from moxi_connector import calllog

    log_dir = calllog.calls_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    for row in rows:
        t = row["at"]
        with (log_dir / f"{calllog.day(t)}.jsonl").open("ab") as fh:
            fh.write((json.dumps({**row, "at": calllog.stamp(t)}) + "\n").encode())


def noon(days_back: int) -> float:
    """Noon in the shown zone, `days_back` days before today."""
    import datetime as dt
    import time

    from moxi import times
    from moxi_connector import uipagedigest

    day = dt.date.fromisoformat(times.day(time.time())) - dt.timedelta(days=days_back)
    return uipagedigest.bounds(day.isoformat())[0] + 12 * 3600


def call_row(t: float, request: str, *, grant: str = "0a0b0c0d") -> dict:
    """A granted tool call's request row at `t`, as the door writes one."""
    return {"at": t, "kind": "request", "request": request, "method": "POST", "route": "mcp",
            "rpc": "tools/call", "tool": "check_messages", "provider": "comms",
            "status": 200, "ms": 41.5, "grant": grant, "client": SECRETS["client"],
            "user_agent": "Claude-User", "returned": 2, "more_waiting": 0}
