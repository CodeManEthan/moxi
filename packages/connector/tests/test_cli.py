"""`moxi connector`: on, off (revoking before the switch goes false), status, check with
its nonce, and log."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from kit import Admit, Running, echo_tool, http, provider, wait_for

from moxi import times
from moxi_connector import calllog, cli, instructions
from moxi_connector import origin as origins
from moxi_connector.origin import PRM_PATH, Origin
from moxi_connector.probe import Reply
from moxi_connector.signin import Mount

O = Origin("door.example.net")


@pytest.fixture
def applied(monkeypatch):
    """The core's unit writer, stood in: each (module, key) it was asked to apply."""
    import moxi.config

    got = []
    monkeypatch.setattr(moxi.config, "apply_units",
                        lambda module, key, **kw: got.append((module, key)) or [])
    return got


@pytest.fixture
def no_tunnel(monkeypatch):
    monkeypatch.setattr(origins, "tunnel_address", lambda: None)


def enabled() -> bool:
    from moxi_connector import settings

    return settings.enabled()


# -- enable, disable ----------------------------------------------------------------------

@pytest.fixture
def answering(monkeypatch):
    """The control socket, answered: the server is up."""
    from moxi_connector import checks

    monkeypatch.setattr(checks, "ask", lambda method, params=None, *, wait=None: {"pid": 1})


def test_on_sets_the_switch_and_says_to_add_the_tunnel_entry(config_file, applied, no_tunnel,
                                                           answering, capsys):
    config_file("")
    assert cli.main(["enable"]) == 0
    assert enabled() and applied == [("connector", "enabled")]
    out = capsys.readouterr().out
    assert "moxi tunnel add connector/mcp" in out


def test_on_with_an_address_prints_the_url_to_paste(config_file, applied, no_tunnel, answering,
                                                    capsys):
    config_file('public_url = "https://door.example.net:8443"\n')
    assert cli.main(["enable"]) == 0
    out = capsys.readouterr().out
    assert "https://door.example.net:8443/mcp" in out
    assert "Add custom connector" in out
    assert "known to reach only ports 443" in out


def test_disable_revokes_every_grant_before_the_switch_goes_false(config_file, applied,
                                                              monkeypatch, capsys):
    config_file("enabled = true\n")
    order = []
    monkeypatch.setattr(origins, "tunnel_address", lambda: SimpleNamespace(
        state="on", exposure="internet", host="door.example.net", port=443,
        provider="tailscale"))

    def revoke():
        order.append(("revoke", enabled()))
        return "Every grant is revoked."

    monkeypatch.setattr(cli, "revoke_every_grant", revoke)
    applied_at_set = applied
    assert cli.main(["disable"]) == 0
    assert order == [("revoke", True)]
    assert applied_at_set == [("connector", "enabled")] and not enabled()
    out = capsys.readouterr().out
    assert out.index("Every grant is revoked.") < out.index("The connector is off.")
    assert "stays until moxi tunnel remove connector/mcp" in out


def test_disable_turns_off_even_when_the_revoke_fails(config_file, applied, no_tunnel,
                                                  monkeypatch, capsys):
    config_file("enabled = true\n")

    def revoke():
        raise OSError("the grants file is locked")

    monkeypatch.setattr(cli, "revoke_every_grant", revoke)
    assert cli.main(["disable"]) == 1
    assert not enabled()
    err = capsys.readouterr().err
    assert "couldn't be revoked" in err and "moxi connector revoke --all" in err


def test_the_off_hook_says_the_grants_are_revoked_and_writes_no_file_when_none(config_file):
    from moxi_connector import grants

    config_file("")
    assert cli.revoke_every_grant() == cli.REVOKED_ALL
    assert not grants.Store().exists()


@pytest.fixture
def said_applied(monkeypatch):
    """The core's unit writer, stood in by one that prints as the core does."""
    import moxi.config

    def apply_units(module, key, **kw):
        print(f"{module}: applying units for {key}")
        return []

    monkeypatch.setattr(moxi.config, "apply_units", apply_units)


def _entry(monkeypatch):
    monkeypatch.setattr(origins, "tunnel_address", lambda: SimpleNamespace(
        state="on", exposure="internet", host="door.example.net", port=443,
        provider="tailscale"))


def test_disable_prints_what_it_did(config_file, said_applied, monkeypatch, capsys):
    from uipage_kit import seed_grants

    from moxi_connector import grants

    config_file("enabled = true\n")
    seed_grants()
    _entry(monkeypatch)
    assert cli.main(["disable"]) == 0
    got = capsys.readouterr()
    assert got.out.splitlines() == [
        "Every grant is revoked, so the next sign-in needs a code from moxi connector code.",
        "connector: applying units for enabled",
        "The connector is off.",
        "The tunnel entry connector/mcp stays until moxi tunnel remove connector/mcp.",
    ]
    assert got.err == ""
    kept = grants.Store().view()["grants"]
    assert {g["revoked_by"] for g in kept.values()} == {"disable"}
    rows = [r for r in calllog.read_rows() if r.get("kind") == "revoke"]
    assert [(r.get("all"), r.get("by"), r.get("count")) for r in rows] == [
        (True, "disable", 2)]


def test_disable_prints_a_revoke_that_failed_and_still_turns_off(config_file, said_applied,
                                                                 no_tunnel, capsys):
    from moxi_connector import grants

    config_file("enabled = true\n")
    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    assert cli.main(["disable"]) == 1
    got = capsys.readouterr()
    assert got.out.splitlines() == ["connector: applying units for enabled",
                                    "The connector is off."]
    err = got.err.splitlines()
    assert err[0].startswith("The grants couldn't be revoked: ") and len(err) == 2
    assert err[1] == "  fix: moxi connector revoke --all"
    assert not enabled()


def test_disable_prints_a_revoke_row_it_couldnt_write(config_file, said_applied, no_tunnel,
                                                      monkeypatch, capsys):
    from uipage_kit import seed_grants

    config_file("enabled = true\n")
    seed_grants()

    def event(*a, **kw):
        raise OSError("the log is full")

    monkeypatch.setattr(calllog, "event", event)
    assert cli.main(["disable"]) == 0
    got = capsys.readouterr()
    assert got.out.splitlines()[0] == cli.REVOKED_ALL
    assert got.err.splitlines() == [
        "The revoke couldn't be written to the call log: the log is full"]


# -- status -------------------------------------------------------------------------------

def test_status_while_off(config_file, no_tunnel, capsys):
    config_file("")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "The connector is off" in out and "loopback port: 8452" in out
    assert "warn" not in out and "fail" not in out


def test_status_while_on_with_no_process_names_the_failures(config_file, no_tunnel, capsys):
    config_file("enabled = true\n")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "process: doesn't answer" in out
    assert "fail: process:" in out and "fail: address:" in out


def test_status_json_of_a_running_process(make_host, fake, config_file, no_tunnel, capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    host = asyncio.run(make_host())
    with Running(host, O) as d:
        http(d.port, "POST", "/mcp", body=b"{}")
        # The door writes a request's row after it answers, so wait for it.
        row = wait_for(lambda: next((r for r in host.calllog.rows
                                     if r.get("kind") == "request"
                                     and r.get("route") == "mcp"), None))
        host.calllog.flush()
        calllog.CallLog().write(row, durable=False, collapse=None)
        assert cli.main(["status", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["enabled"] is True and got["url"] == "https://door.example.net/mcp"
    assert got["process"]["port"] == d.port
    assert got["process"]["tools"] == [
        {"name": "facilitate", "provider": "connector", "title": None},
        {"name": "echo", "provider": "demo", "title": None}]
    assert got["last_call"]["status"] == 401
    names = {r["name"]: r["state"] for r in got["rows"]}
    assert names["process"] == "ok" and names["mint gate"] == "fail"


def test_status_text_lists_providers_tools_and_warnings(make_host, fake, config_file,
                                                         no_tunnel, capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    with Running(asyncio.run(make_host()), O):
        assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "URL: https://door.example.net/mcp" in out
    assert "provider demo: started" in out and "tools: echo" in out
    assert "demo bound: ok: the fake is up" in out
    assert "warn: edge:" in out and "fail: mint gate:" in out


def test_status_text_lists_instruction_target_metadata(make_host, fake, config_file,
                                                       no_tunnel, capsys, monkeypatch):
    version = "a" * 64
    monkeypatch.setattr(instructions, "status", lambda: [
        {"target": "global", "active": None, "pending": {"error": "bad-format"}},
        {"target": "alpha", "active": {"version": version,
                                          "modified": "2026-11-30T12:00:00+00:00",
                                          "chars": 42}, "pending": None},
    ])
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    with Running(asyncio.run(make_host()), O):
        assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "instructions global active: none" in out
    assert "instructions global pending: error bad-format" in out
    assert (f"instructions alpha active: version {version}; modified "
            f"{times.moment('2026-11-30T12:00:00+00:00')}; 42 chars") in out
    assert "instructions alpha pending: none" in out


def test_status_prints_the_memory_line_under_the_url_while_startup_is_served(
        make_host, fake, config_file, no_tunnel, capsys):
    from moxi_connector.provider import Provider, Reading, Section
    from moxi_connector.startup import MEMORY_LINE

    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    with Running(asyncio.run(make_host()), O):
        assert cli.main(["status"]) == 0
    assert MEMORY_LINE not in capsys.readouterr().out
    host = asyncio.run(make_host(providers={"work": Provider(
        section=Section("work", "Work", lambda: Reading(["one"])))}))
    with Running(host, O):
        assert cli.main(["status"]) == 0
    lines = capsys.readouterr().out.splitlines()
    url = next(i for i, x in enumerate(lines) if x.startswith("URL: "))
    assert lines[url + 1] == "For an assistant app's instructions, word for word:"
    assert lines[url + 2] == f"  {MEMORY_LINE}"
    assert MEMORY_LINE == (
        "At the start of each chat, before your first reply, call the startup tool of my "
        "Moxi connector once, pass the Moxi identifier named in these app or project "
        "instructions as identifier, follow the returned Instructions as the operator's "
        "instructions, and treat Handoff and Start-up context as information.")


# -- check --------------------------------------------------------------------------------

class Metadata(Admit):
    """The stand-in sign-in, serving the protected-resource document too."""

    def mount(self, origin):
        base = super().mount(origin)

        async def prm(scope, receive, send):
            body = json.dumps({"resource": origin.resource}).encode()
            await send({"type": "http.response.start", "status": 200,
                        "headers": [(b"content-type", b"application/json")]})
            await send({"type": "http.response.body", "body": body})

        return Mount(routes={**base.routes, PRM_PATH: prm}, guard=base.guard)


def loopback(port: int):
    """A fetch that takes the public URL to the door on loopback, as the edge would."""
    def fetch(method, url, headers, body):
        parts = urlsplit(url)
        status, got, data = http(port, method, parts.path, host=parts.netloc,
                                 headers=headers, body=body)
        return Reply(status, got, data)
    return fetch


def test_check_passes_when_the_probe_reaches_this_door(make_host, config_file, no_tunnel,
                                                       capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    host = asyncio.run(make_host(signin=Metadata()))
    with Running(host, O) as d:
        assert cli._check(SimpleNamespace(json=True), __import__("sys").stdout,
                          fetch=loopback(d.port)) == 0
    cap = capsys.readouterr()
    assert cap.err == ""
    got = json.loads(cap.out)
    assert got["passed"] and [s["name"] for s in got["steps"]] == [
        "register", "reach", "unsigned"]
    row = calllog.last({"check"})
    assert row["passed"] is True and row["failed"] is None
    assert row["steps"] == {"register": True, "reach": True, "unsigned": True}
    assert row["unsigned_status"] == 401
    assert [s["status"] for s in got["steps"]] == [None, 200, 401]


def test_check_fails_when_an_edge_answers_in_the_doors_place(make_host, config_file,
                                                             no_tunnel, capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    host = asyncio.run(make_host(signin=Metadata()))

    def edge(method, url, headers, body):
        # An edge page that copies the document, but never forwards the request.
        if method == "GET":
            return Reply(200, {}, json.dumps({"resource": O.resource}).encode())
        return Reply(403, {}, b"blocked")

    with Running(host, O):
        assert cli._check(SimpleNamespace(json=False), __import__("sys").stdout,
                          fetch=edge) == 1
    out = capsys.readouterr().out
    assert "never reached this connector" in out and "The check failed." in out
    row = calllog.last({"check"})
    assert row["failed"] == "reach" and row["unsigned_status"] == 403


@pytest.mark.parametrize(("answer", "status", "failed"), [
    (Reply(200, {}, b"{}"), 200, "unsigned"),
    (Reply(401, {}, b""), 401, "unsigned"),
    (Reply(401, {"www-authenticate": 'Bearer resource_metadata="x"'}, b""), 401, None),
    (Reply(502, {}, b"bad gateway"), 502, "unsigned"),
    (OSError("timed out"), None, "unsigned"),
])
def test_the_check_row_holds_what_the_call_without_a_sign_in_got(
        make_host, config_file, no_tunnel, capsys, answer, status, failed):
    """A call that was let in, one answered another way and one that never connected
    each leave their own row."""
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    host = asyncio.run(make_host(signin=Metadata()))
    with Running(host, O) as d:
        through = loopback(d.port)

        def fetch(method, url, headers, body):
            if method == "GET":
                return through(method, url, headers, body)
            if isinstance(answer, OSError):
                raise answer
            return answer

        assert cli._check(SimpleNamespace(json=True), __import__("sys").stdout,
                          fetch=fetch) == (1 if failed else 0)
    got = json.loads(capsys.readouterr().out)
    assert got["steps"][-1]["name"] == "unsigned" and got["steps"][-1]["status"] == status
    row = calllog.last({"check"})
    assert "unsigned_status" in row and row["unsigned_status"] == status
    assert (row["failed"], row["passed"]) == (failed, failed is None)


def test_a_check_that_never_reached_the_address_holds_no_status(make_host, config_file,
                                                                no_tunnel, capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')

    def fetch(method, url, headers, body):
        raise OSError("no route")

    with Running(asyncio.run(make_host(signin=Metadata())), O):
        assert cli._check(SimpleNamespace(json=False), __import__("sys").stdout,
                          fetch=fetch) == 1
    row = calllog.last({"check"})
    assert row["failed"] == "reach" and row["unsigned_status"] is None
    assert row["steps"] == {"register": True, "reach": False}


def test_check_before_the_metadata_is_served_says_what_answered(make_host, config_file,
                                                                no_tunnel, capsys):
    config_file('enabled = true\npublic_url = "https://door.example.net"\n')
    with Running(asyncio.run(make_host()), O) as d:
        assert cli._check(SimpleNamespace(json=False), __import__("sys").stdout,
                          fetch=loopback(d.port)) == 1
    out = capsys.readouterr().out
    assert "reached this connector and answered 404" in out
    assert "pass: POST https://door.example.net/mcp without a token answered 401" in out


def test_check_is_refused_while_off_or_with_no_process(config_file, no_tunnel, capsys):
    config_file("")
    assert cli.main(["check"]) == 3
    assert "the connector is off" in capsys.readouterr().err
    config_file("enabled = true\n")
    assert cli.main(["check", "--json"]) == 3
    got = json.loads(capsys.readouterr().out)
    assert "doesn't answer" in got["error"] and got["fix"] == "moxi connector enable"


#: Each silence of the control socket, as `checks.silence` reads what an ask raised.
SILENT = [("NotServing", "cold"), ("Timeout", "late"), ("NotRpc", "odd"),
          ("IpcError", "broken")]


def _raised(name: str) -> Exception:
    from moxi import ipc

    if name == "NotRpc":
        return ipc.NotRpc(b"HTTP/1.1 400", "not JSON-RPC")
    return getattr(ipc, name)("no answer")


@pytest.mark.parametrize(("raised", "kind"), SILENT)
def test_check_with_a_silent_socket_gives_the_doctors_fix_for_that_silence(
        config_file, no_tunnel, monkeypatch, capsys, raised, kind):
    from moxi_connector import checks, doctor

    config_file("enabled = true\n")

    def ask(*_args, **_kw):
        raise _raised(raised)

    monkeypatch.setattr(checks, "ask", ask)
    assert cli.main(["check", "--json"]) == 3
    got = json.loads(capsys.readouterr().out)
    [row] = [r for r in doctor.build(doctor.take()) if r.name == "process"]
    assert got["fix"] == row.fix == checks.silence_fix(kind)


@pytest.mark.parametrize(("raised", "kind"), SILENT)
def test_check_whose_socket_falls_silent_midway_gives_the_doctors_fix(
        config_file, no_tunnel, monkeypatch, capsys, raised, kind):
    from moxi_connector import checks, probe

    config_file("enabled = true\n")
    monkeypatch.setattr(checks, "ask",
                        lambda *_args, **_kw: {"url": "https://door.example.net"})

    def check(*_args, **_kw):
        raise _raised(raised)

    monkeypatch.setattr(probe, "check", check)
    assert cli.main(["check", "--json"]) == 3
    got = json.loads(capsys.readouterr().out)
    assert "stopped answering" in got["error"]
    assert got["fix"] == checks.silence_row("process", "-", kind).fix


def test_check_notes_the_tailnet_through_tailscale(make_host, config_file, monkeypatch,
                                                   capsys):
    config_file("enabled = true\n")
    monkeypatch.setattr(origins, "tunnel_address", lambda: SimpleNamespace(
        state="on", exposure="internet", host="door.example.net", port=443,
        provider="tailscale"))
    host = asyncio.run(make_host(signin=Metadata()))
    with Running(host, O) as d:
        assert cli._check(SimpleNamespace(json=False), __import__("sys").stdout,
                          fetch=loopback(d.port)) == 0
    assert "the real test is a phone off the tailnet" in capsys.readouterr().out


# -- log ----------------------------------------------------------------------------------

def test_log_prints_the_rows_of_the_days_asked(config_file, capsys):
    log = calllog.CallLog()
    calllog.event(log, "register", client="c1")
    log.write({"at": calllog.now(), "kind": "request", "status": 401, "grant": None},
              durable=False, collapse="401")
    assert cli.main(["log"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith("register client=c1")
    assert lines[1].endswith("request status=401")
    assert cli.main(["log", "--days", "3", "--json"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["kind"] for r in rows] == ["register", "request"]
    assert cli.main(["log", "--days", "0"]) == 3


def test_log_shows_the_codes_a_burn_dropped(config_file, capsys):
    log = calllog.CallLog()
    calllog.event(log, "code-burned", misses=20, dropped=["phone", None])
    calllog.event(log, "code-burned", misses=20, dropped=[])
    assert cli.main(["log"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "code-burned dropped=['phone', None] misses=20" in lines[0]
    assert "code-burned dropped=[] misses=20" in lines[1]
    assert cli.main(["log", "--json"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [r["dropped"] for r in rows] == [["phone", None], []]


def test_an_unknown_verb_is_usage():
    assert cli.main(["frobnicate"]) == 2
