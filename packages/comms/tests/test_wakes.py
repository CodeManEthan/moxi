"""Wake routes: `wakes.json`'s read and write rule, the route each name rings by, the
webhook sender against a local HTTPS server, the ringer's webhook path, `ring_chat` for a
webhook name, the readers of the wake word, and the `wake` verbs. No test reaches the
network, a real chat, the real keychain or the real `claude`."""

from __future__ import annotations

import asyncio
import datetime
import http.server
import json
import os
import ssl
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from moxi import files, modules

if not modules.load("connector", interface=1).ok:
    pytest.skip("the connector module is not installed", allow_module_level=True)

from moxi_comms import chat_address as address
from moxi_comms import cli, ring, secrets, sending, wakes
from moxi_comms import gate
from moxi_comms.connector.ringer import Ringer

from conftest import write_config
from test_ring import CLAUDE, NAMES, T0, Clock, FakeLink, Runner, msg, redactor

ME = NAMES[0]
OTHER = NAMES[1]
URL = "https://localhost/hook"
KEY = "k-" + "x" * 40
A = "session_" + "a1" * 12


# --------------------------------------------------------------------------- fakes

class FakeChain:
    """The credential chain's three calls over a dict, two steps deep; `broken` makes
    `get` raise as a step that breaks."""

    def __init__(self):
        self.steps = {"keychain": {}, "store": {}}
        self.broken = False
        self.gets = 0

    def get(self, secret_id, *, owner=None):
        self.gets += 1
        if self.broken:
            raise secrets.SecretStepFailed(f"cannot resolve {secret_id}: the keychain "
                                           "step failed (Locked).")
        for held in self.steps.values():
            if secret_id in held:
                return {"value": held[secret_id], "note": ""}
        raise secrets.SecretNotFound(f"cannot resolve {secret_id}")

    def put(self, secret_id, value, *, owner):
        self.steps["keychain"][secret_id] = value
        return "keychain"

    def delete(self, secret_id, *, owner):
        return [name for name, held in self.steps.items()
                if held.pop(secret_id, None) is not None]


@pytest.fixture
def chain():
    return FakeChain()


def put_route(chain, identity=ME, url=URL, key=KEY):
    return wakes.set_route(identity, url, key, chain=chain, now=T0)


# --------------------------------------------------------------------------- the read

def test_a_missing_file_has_no_entries_and_every_name_takes_the_claude_route(chain):
    assert wakes.read().state == wakes.MISSING
    assert wakes.route(ME, keys=True, chain=chain).kind == wakes.CLAUDE
    assert chain.gets == 0


@pytest.mark.parametrize("text", ["{not json", "[]", '{"x": {"route": "mail"}}',
                                  '{"x": {"route": "webhook", "url": 3, "set_at": "t"}}'])
def test_text_that_isnt_the_files_shape_holds_every_ring(text, chain):
    wakes.path().parent.mkdir(parents=True, exist_ok=True)
    wakes.path().write_text(text)
    got = wakes.route(ME, keys=True, chain=chain)
    assert got.kind == wakes.HELD and got.why.startswith("wakes.json can't be read (")
    assert got.why.endswith("), so no wake rings; fix or remove the file")
    assert chain.gets == 0


def test_another_error_at_the_open_is_unreadable(monkeypatch):
    def refuse(self):
        raise IsADirectoryError(21, "Is a directory")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert wakes.read().state == wakes.UNREADABLE


def test_a_windows_sharing_violation_is_retried_and_reads_the_new_file(chain, monkeypatch):
    put_route(chain)
    real, fails = Path.read_bytes, []

    def flaky(self):
        if self.name == wakes.FILE and len(fails) < 2:
            fails.append(1)
            raise PermissionError(13, "sharing violation")
        return real(self)

    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(Path, "read_bytes", flaky)
    got = wakes.read()
    assert got.state == wakes.READ and ME in got.entries and len(fails) == 2


def test_a_sharing_violation_past_the_window_is_unreadable(monkeypatch):
    def refuse(self):
        raise PermissionError(13, "sharing violation")

    monkeypatch.setattr(files, "_WINDOWS", True)
    monkeypatch.setattr(files, "REPLACE_RETRY", 0.1)
    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert wakes.read().state == wakes.UNREADABLE


def test_a_read_while_writers_replace_the_file_sees_it_whole(chain):
    put_route(chain)
    seen, stop = [], threading.Event()

    def reader():
        while not stop.is_set():
            seen.append(wakes.read().state)

    thread = threading.Thread(target=reader)
    thread.start()
    try:
        for n in range(40):
            put_route(chain, url=f"https://localhost/hook{n}")
            wakes.mark_stale(ME, wakes.read().entries[ME], 404)
    finally:
        stop.set()
        thread.join()
    assert seen and set(seen) == {wakes.READ}


# --------------------------------------------------------------------------- the route

def test_a_webhook_name_rings_its_url_only_with_the_key_stored_for_that_url(chain):
    put_route(chain)
    got = wakes.route(ME, keys=True, chain=chain)
    assert (got.kind, got.key, got.why, got.host) == (wakes.WEBHOOK, KEY, None, "localhost")
    assert KEY not in repr(got)
    assert wakes.route(OTHER, keys=True, chain=chain).kind == wakes.CLAUDE


def test_an_edited_url_an_entry_with_no_key_and_a_bad_value_ring_nothing(chain):
    put_route(chain)
    entries = json.loads(wakes.path().read_text())
    entries[ME]["url"] = "https://elsewhere.example/hook"
    entries[OTHER] = {**entries[ME], "url": URL}
    wakes.path().write_text(json.dumps(entries))
    edited = wakes.route(ME, keys=True, chain=chain)
    assert edited.key is None
    assert edited.why == wakes.MISMATCH_TEXT.format(identity=ME)
    assert wakes.route(OTHER, keys=True, chain=chain).why == wakes.NO_KEY_TEXT.format(
        identity=OTHER)
    chain.steps["keychain"][wakes.secret_id(OTHER)] = f"md5:{'0' * 64}:{KEY}"
    assert wakes.route(OTHER, keys=True, chain=chain).why == wakes.MISMATCH_TEXT.format(
        identity=OTHER)


def test_a_chain_step_that_breaks_holds_the_webhook_name_and_never_falls_back(chain):
    put_route(chain)
    chain.broken = True
    got = wakes.route(ME, keys=True, chain=chain)
    assert got.kind == wakes.WEBHOOK and got.key is None and "keychain step failed" in got.why


def test_the_value_holds_the_urls_hash_and_the_key_in_one(chain):
    put_route(chain)
    value = chain.steps["keychain"][wakes.secret_id(ME)]
    assert value == f"sha256:{wakes.url_hash(URL)}:{KEY}"
    assert len(wakes.value_for(URL, "k" * wakes.KEY_MAX_CHARS)) == 1096


# --------------------------------------------------------------------------- the writers

@pytest.mark.parametrize("url,why", [
    ("http://example.com/h", "isn't https://"),
    ("https://user:pw@example.com/h", "user name or password"),
    ("https://example.com/h#frag", "fragment"),
    ("https://127.0.0.1/h", "IP address"),
    ("https://[::1]/h", "IP address"),
    ("https:///h", "isn't a DNS name"),
    ("https://exa_mple.com/h", "isn't a DNS name"),
])
def test_wake_set_refuses_a_url_that_isnt_a_plain_https_dns_one(url, why):
    assert why in wakes.check_url(url)


def test_a_plain_https_url_with_a_port_and_query_is_taken():
    assert wakes.check_url("https://api.example.com:8443/hooks/x?y=1") is None


@pytest.mark.parametrize("key,why", [
    ("", "empty"), ("a b", "whitespace"), ("k" * 1025, "over 1024"),
    ("k\u20ac", "outside printable ASCII"), ("k\u00e9", "outside printable ASCII"),
    ("k\x7f", "outside printable ASCII"), ("k\x00", "outside printable ASCII")])
def test_wake_set_refuses_an_empty_spaced_long_or_non_ascii_key(key, why):
    got = wakes.check_key(key)
    assert why in got and all(ch not in got for ch in key if not ch.isascii())
    assert wakes.check_key("k" * 1024) is None
    assert wakes.check_key("".join(chr(c) for c in range(0x21, 0x7f))) is None


def test_a_stored_key_that_check_key_refuses_is_no_key_and_rings_nothing(chain):
    put_route(chain)
    chain.steps["keychain"][wakes.secret_id(ME)] = wakes.value_for(URL, "k\u20ac")
    got = wakes.route(ME, keys=True, chain=chain)
    assert got.key is None and got.why == wakes.MISMATCH_TEXT.format(identity=ME)
    r = ringer(chain)
    r.link.push(msg(1))
    assert once(r) == float(ring.RING_BACKOFF_S) and r.send.calls == []


def test_set_writes_the_entry_0600_and_remove_takes_both_away(chain):
    assert put_route(chain) == "keychain"
    entry = json.loads(wakes.path().read_text())[ME]
    assert entry == {"route": "webhook", "url": URL, "set_at": address.stamp(T0),
                     "stale": None}
    if os.name != "nt":
        assert wakes.path().stat().st_mode & 0o777 == 0o600
    chain.steps["store"][wakes.secret_id(ME)] = "old"
    assert wakes.remove_route(ME, chain=chain) == (True, ["keychain", "store"])
    assert ME not in wakes.read().entries
    assert chain.steps == {"keychain": {}, "store": {}}
    assert wakes.remove_route(ME, chain=chain) == (False, [])


def test_a_fresh_read_that_finds_the_file_unreadable_writes_nothing(chain):
    wakes.path().parent.mkdir(parents=True, exist_ok=True)
    wakes.path().write_text("{broken")
    with pytest.raises(wakes.Unreadable):
        put_route(chain)
    assert wakes.path().read_text() == "{broken"
    assert wakes.secret_id(ME) in chain.steps["keychain"]      # stopped between the two
    with pytest.raises(wakes.Unreadable):
        wakes.remove_route(ME, chain=chain)
    assert wakes.secret_id(ME) in chain.steps["keychain"]
    assert wakes.mark_stale(ME, {"url": URL, "set_at": "x"}, 404) is False


def test_the_stale_mark_writes_only_into_the_entry_the_ring_rang(chain):
    put_route(chain)
    rung = dict(wakes.read().entries[ME])
    wakes.set_route(ME, URL, KEY, chain=chain, now=T0 + 5)       # a set between
    assert wakes.mark_stale(ME, rung, 401) is False
    assert wakes.read().entries[ME]["stale"] is None
    rung = dict(wakes.read().entries[ME])
    wakes.remove_route(ME, chain=chain)                          # a remove between
    assert wakes.mark_stale(ME, rung, 401) is False
    assert ME not in wakes.read().entries
    put_route(chain)
    assert wakes.mark_stale(ME, wakes.read().entries[ME], 410) is True
    assert wakes.read().entries[ME]["stale"]["status"] == 410
    assert "refused with 410" in wakes.route(ME, keys=True, chain=chain).why


# --------------------------------------------------------------------------- the server

def _cert(tmp: Path) -> tuple[Path, Path]:
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]),
                           critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = tmp / "cert.pem", tmp / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path


class Hook(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):  # noqa: N802 -- http.server's name
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append((self.path, dict(self.headers), body))
        if self.path.startswith("/slow"):
            time.sleep(1.5)
            return
        code = int(self.path.rsplit("/", 1)[-1]) if self.path[1:2] == "s" else 200
        self.send_response(code)
        if code == 302:
            self.send_header("Location", "/s/200")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")


@pytest.fixture
def server(tmp_path):
    cert, key = _cert(tmp_path)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hook)
    httpd.daemon_threads = True
    httpd.seen = []
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    httpd.socket = tls.wrap_socket(httpd.socket, server_side=True)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    trust = ssl.create_default_context(cafile=str(cert))
    try:
        yield SimpleNamespace(base=f"https://localhost:{httpd.server_address[1]}",
                              seen=httpd.seen, trust=trust)
    finally:
        httpd.shutdown()
        httpd.server_close()


def post(server, path, **kw):
    return wakes.send(server.base + path, KEY, "the ring's text", context=server.trust,
                      **kw)


def test_a_2xx_is_accepted_with_the_bearer_the_body_and_the_user_agent(server):
    got = post(server, "/hooks/a?x=1")
    assert (got.cls, got.status) == (wakes.ACCEPTED, 200)
    [(path, headers, body)] = server.seen
    assert path == "/hooks/a?x=1"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert headers["Content-Type"] == "application/json"
    assert headers["User-Agent"] == "moxi-comms"
    assert json.loads(body) == {"text": "the ring's text"}


@pytest.mark.parametrize("code", [401, 403, 404, 410])
def test_a_refusal_that_means_the_route_is_gone_is_refused_with_its_status(server, code):
    got = post(server, f"/s/{code}")
    assert (got.cls, got.status) == (wakes.REFUSED, code)
    assert got.reason == f"localhost answered {code}" and KEY not in got.reason


@pytest.mark.parametrize("code", [500, 429, 302])
def test_any_other_status_is_refused_and_a_redirect_is_not_followed(server, code):
    got = post(server, f"/s/{code}")
    assert (got.cls, got.status) == (wakes.REFUSED, code)
    assert [path for path, _h, _b in server.seen] == [f"/s/{code}"]


def test_a_certificate_the_default_check_refuses_is_couldnt_reach_and_says_why(server):
    got = wakes.send(server.base + "/hooks", KEY, "t")
    assert (got.cls, got.reason, got.status) == (
        wakes.REFUSED, "couldn't reach localhost: its certificate didn't pass the check on "
        "this machine", None)
    assert server.seen == []


def test_a_closed_port_is_couldnt_reach(server):
    got = wakes.send("https://localhost:1/hooks", KEY, "t", context=server.trust,
                     timeout_s=5)
    assert (got.cls, got.reason) == (wakes.REFUSED, "couldn't reach localhost")


def test_a_timeout_after_sending_began_is_unknown(server):
    got = post(server, "/slow", timeout_s=0.5)
    assert got.cls == wakes.UNKNOWN and KEY not in got.reason and "/slow" not in got.reason


def test_a_stop_before_the_connection_opened_is_an_abort(server):
    stop = threading.Event()
    stop.set()
    assert post(server, "/hooks", cancelled=stop).cls == wakes.ABORT
    assert server.seen == []


def test_no_proxy_is_read(server, monkeypatch):
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    assert post(server, "/hooks").cls == wakes.ACCEPTED


# --------------------------------------------------------------------------- the ringer

class Sender:
    def __init__(self, *answers):
        self.answers = list(answers) or [wakes.Sent(wakes.ACCEPTED, None, 200)]
        self.calls = []

    def __call__(self, url, key, text, *, cancelled=None):
        self.calls.append((url, key, text))
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]


def ringer(chain, *, live=True, sender=None, resolver=lambda s: CLAUDE, identity=ME):
    link = FakeLink()
    tools = SimpleNamespace(link=link, waiting=0, _opening=asyncio.Lock(), awaited=set())
    run, send = Runner(), sender or Sender()
    one = Ringer(tools, identity=identity, names=NAMES, clock=Clock(), run=run,
                 redaction=lambda: (redactor, None), resolver=resolver,
                 live=lambda: live,
                 router=lambda: wakes.route(identity, keys=True, chain=chain), sender=send)
    return SimpleNamespace(link=link, tools=tools, run=run, send=send, ringer=one,
                           clock=one.clock)


def once(r):
    async def go():
        r.tools._opening = asyncio.Lock()
        return await r.ringer.once()
    return asyncio.run(go())


def test_a_webhook_name_with_no_address_file_rings_its_webhook(chain):
    put_route(chain)
    r = ringer(chain)
    r.link.push(msg(1))
    assert not address.address_path(name=ME, names=NAMES).exists()
    assert once(r) == 0
    [(url, key, text)] = r.send.calls
    assert (url, key) == (URL, KEY) and text.startswith("[comms] mail for claude-app")
    assert r.run.calls == []
    doc = ring.view(address.read(name=ME, names=NAMES))
    assert doc["messages"]["1"]["state"] == ring.DONE and doc.get("session") is None
    assert doc["webhook_last"]["cls"] == wakes.ACCEPTED
    assert r.ringer.status_rows()[0][2].startswith("by webhook to localhost; last attempt 1")


def test_a_webhook_name_with_an_address_too_rings_only_the_webhook(chain):
    address.record_session(ME, A, names=NAMES)
    put_route(chain)
    r = ringer(chain)
    r.link.push(msg(1))
    once(r)
    assert len(r.send.calls) == 1 and r.run.calls == []
    assert address.wake_state(address.read(name=ME, names=NAMES), ME) == address.UNTRIED


def test_a_startup_between_two_webhook_rings_keeps_the_clock_and_states(chain):
    put_route(chain)
    r = ringer(chain, sender=Sender(wakes.Sent(wakes.REFUSED, "localhost answered 500",
                                               500)))
    r.link.push(msg(1))
    once(r)
    before = ring.view(address.read(name=ME, names=NAMES))
    assert before["fails"] == 1 and before["messages"]["1"]["state"] == ring.REFUSED
    address.record_session(ME, A, names=NAMES)
    after = ring.view(address.read(name=ME, names=NAMES))
    assert {k: after[k] for k in ("seq", "fails", "next_ring_at", "messages")} == {
        k: before[k] for k in ("seq", "fails", "next_ring_at", "messages")}
    r.clock.t += 3600
    r.link.push(msg(1))
    once(r)
    assert len(r.send.calls) == 2 and r.run.calls == []


def test_without_a_live_sign_in_a_webhook_name_rings_nothing(chain):
    put_route(chain)
    r = ringer(chain, live=False)
    r.link.push(msg(1))
    assert once(r) is None and r.send.calls == [] and r.run.calls == []
    assert "none does now" in r.ringer.status_rows()[0][2]


def test_a_machine_with_no_claude_still_rings_a_webhook(chain):
    put_route(chain)
    r = ringer(chain, resolver=lambda s: None)
    r.link.push(msg(1))
    once(r)
    assert len(r.send.calls) == 1 and not r.ringer.missing


@pytest.mark.parametrize("edit", ["url", "no-key", "removed"])
def test_an_edited_file_rings_no_url_and_no_other_route(chain, edit):
    put_route(chain)
    if edit == "url":
        entries = json.loads(wakes.path().read_text())
        entries[ME]["url"] = "https://elsewhere.example/hook"
        wakes.path().write_text(json.dumps(entries))
    elif edit == "no-key":
        chain.steps["keychain"].clear()
    else:
        wakes.path().write_text("{}")
    r = ringer(chain)
    r.link.push(msg(1))
    once(r)
    assert r.send.calls == []
    assert r.run.calls == []               # removed: no address recorded, so nothing


def test_a_removed_entry_moves_the_name_to_the_claude_route(chain):
    address.record_session(ME, A, names=NAMES)
    r = ringer(chain)
    r.link.push(msg(1))
    once(r)
    assert r.send.calls == [] and [c[1] for c in r.run.calls] == [A]


def test_a_404_marks_the_route_stale_and_it_rings_no_more(chain):
    put_route(chain)
    r = ringer(chain, sender=Sender(wakes.Sent(wakes.REFUSED, "localhost answered 404",
                                               404)))
    r.link.push(msg(1))
    once(r)
    assert wakes.read().entries[ME]["stale"]["status"] == 404
    r.clock.t += 3600
    r.link.push(msg(2))
    once(r)
    assert len(r.send.calls) == 1
    assert "refused with 404" in r.ringer.status_rows()[0][2]


def test_an_unreadable_file_holds_the_claude_route_too(chain):
    address.record_session(ME, A, names=NAMES)
    wakes.path().write_text("{broken")
    r = ringer(chain)
    r.link.push(msg(1))
    assert once(r) == float(ring.RING_BACKOFF_S)
    assert r.run.calls == [] and r.send.calls == []
    assert r.ringer.status_rows()[0][2].startswith("wakes.json can't be read")


# --------------------------------------------------------------------------- other readers

def test_ring_chat_rings_nothing_for_a_webhook_name_and_fails_on_an_unreadable_file(chain):
    address.record_session(ME, A, names=NAMES)
    put_route(chain)
    run = Runner()
    got = ring.ring_chat(by="launcher", what="a line", run=run)
    assert got.state == "off" and "rings by webhook" in got.why and run.calls == []
    wakes.path().write_text("{broken")
    got = ring.ring_chat(by="launcher", what="a line", run=run)
    assert got.state == "failed" and got.why.startswith("wakes.json can't be read")


def test_a_webhook_name_gets_no_wake_line_and_its_address_row_names_the_route(chain):
    put_route(chain)
    assert address.wake_line(ME, names=NAMES) is None
    [(label, level, text)] = address.status_rows(ME, names=NAMES)
    assert level == "ok" and "rings by its wake route" in text


def test_the_sender_is_told_a_webhook_name_is_asleep_only_while_its_route_is_stale(chain):
    write_config(None, f'[connector]\nidentities = ["{OTHER}"]\n')
    ctx = SimpleNamespace(env=dict(os.environ))
    targets = [SimpleNamespace(label=name, adapter="connector") for name in NAMES]
    address.record_session(OTHER, A, names=NAMES)
    assert sending._asleep(ctx, targets) == {ME: sending.CHAT_ASLEEP}
    put_route(chain)
    assert sending._asleep(ctx, targets) == {}
    rung = wakes.read().entries[ME]
    assert wakes.mark_stale(ME, rung, 404, now=T0)
    assert sending._asleep(ctx, targets) == {ME: sending.CHAT_ASLEEP}
    wakes.path().write_text("{broken")
    assert sending._asleep(ctx, targets) == {ME: sending.CHAT_ASLEEP,
                                             OTHER: sending.CHAT_ASLEEP}


# --------------------------------------------------------------------------- the verbs

def ctx(env):
    lines = []
    return SimpleNamespace(env=env, say=lines.append, lines=lines)


def args(action, *, identity=ME, webhook=URL, json_=False):
    return SimpleNamespace(action=action, identity=identity, webhook=webhook, json=json_)


def test_wake_set_inside_a_session_is_refused_in_its_own_words():
    c = ctx({**os.environ, "MOXI_COMMS_OPERATOR": "900001", "MOXI_COMMS_NAME": "planner"})
    assert cli.cmd_wake(args("set"), c) == 3
    assert "Run moxi comms wake set in your own terminal" in c.lines[-1]
    assert wakes.read().state == wakes.MISSING


def test_the_walk_refuses_a_process_inside_a_stand_in_session_in_the_verbs_words():
    from test_connector_gate import SESSION, TABLE, peer

    words = gate.PEER_REFUSED_FOR.format(by="comms", verb="moxi comms wake remove")
    assert gate.peer(peer(202), view=TABLE, records=SESSION, alive=lambda i: True,
                     refusal=words) == words
    assert gate.peer(peer(101), view=TABLE, records=SESSION, alive=lambda i: True,
                     refusal=words) is None


def test_wake_set_list_and_remove_never_show_the_key(chain, monkeypatch):
    monkeypatch.setattr(cli, "_wake_gate", lambda ctx, verb: None)
    monkeypatch.setattr(cli, "_wake_key", lambda ctx: KEY)
    monkeypatch.setattr(secrets, "from_config", lambda *a, **k: chain)
    c = ctx(dict(os.environ))
    assert cli.cmd_wake(args("set", webhook=URL), c) == 0
    assert cli.cmd_wake(args("list"), c) == 0
    assert cli.cmd_wake(args("list", json_=True), c) == 0
    [row] = json.loads(c.lines[-1])["routes"]
    assert (row["identity"], row["host"], row["key"], row["matches"]) == (
        ME, "localhost", "held", True)
    assert cli.cmd_wake(args("remove"), c) == 0
    assert cli.cmd_wake(args("set", identity="not-ours"), c) == 2
    assert all(KEY not in line and "/hook" not in line for line in c.lines)
