"""An agent's own web server: `moxi tunnel add services/NAME --loopback-port PORT`, its six
checks in their order with nothing asked when one fails, the server's answers to the two
requests against real servers on this computer, the person's request, and the entry as
its own declaration."""

from __future__ import annotations

import contextlib
import itertools
import socket
import threading
import time
from dataclasses import replace
from typing import NamedTuple

import pytest

from fake_services import FakeServices
from fake_tailscale import HOST, status
from local_servers import serving
from moxi_tunnel import acts, asking, cli, locks, own, probe, record
from moxi_tunnel.errors import Busy, Refused, UsageError

#: The probe's own list of this computer's addresses, which conftest stands in for.
REAL_ADDRESSES = probe.addresses


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


@pytest.fixture
def svc(services):
    """services installed, with the agent's service `web`, a daemon that is on."""
    fake = FakeServices()
    fake.add("web")
    services["api"] = fake
    return fake


#: The stand-in for an address of this computer that isn't loopback. The test fence lets a
#: test connect to loopback alone, so the probe's list of the computer's addresses is
#: this one, which a server binds as it would bind a LAN address.
LAN = "127.0.0.2"


@pytest.fixture
def lan(monkeypatch):
    """`LAN` as this computer's one address but loopback, or a skip where it can't be
    listened on (macOS has only 127.0.0.1 on its loopback until one is added)."""
    with socket.socket() as sock:
        try:
            sock.bind((LAN, 0))
        except OSError as exc:
            pytest.skip(f"{LAN} can't be listened on here ({exc})")
    monkeypatch.setattr(probe, "addresses", lambda: [LAN])
    return LAN


def add(port: int, ask, **kw):
    return acts.add("services/web", loopback_port=port, ask=ask, **kw)


class Never:
    """A confirm that must never be called."""

    def __call__(self, lines):
        raise AssertionError(f"asked: {lines}")


def nothing_changed(tailscale) -> None:
    assert tailscale.changes() == []
    assert "services/web" not in record.read().entries


# -- the target and its options ---------------------------------------------------------------

def test_cloudflare_is_refused_for_an_own_server(svc, tailscale):
    with pytest.raises(Refused) as got:
        acts.add("services/web", provider_name="cloudflare", loopback_port=5173, ask=Never())
    assert "open internet for your own server isn't possible yet" in got.value.reason
    nothing_changed(tailscale)


def _recorded_web(yes, server) -> record.Entry:
    add(server.port, yes)
    return record.read().entries["services/web"]


def test_the_bare_name_of_an_own_server_is_refused_cloudflare(svc, tailscale, cf, yes):
    with serving("any") as server:
        before = _recorded_web(yes, server)
        with pytest.raises(Refused) as got:
            acts.add("web", provider_name="cloudflare", hostname="web.example.com",
                     ask=Never())
    assert got.value.reason == own.NO_INTERNET
    assert record.read().entries["services/web"] == before


def test_an_own_server_whose_entry_is_cloudflares_is_refused_by_its_bare_name(
        svc, tailscale, cf, yes):
    with serving("any") as server:
        before = _recorded_web(yes, server)
        with locks.held(core=True):
            record.commit({"services/web": replace(before, provider="cloudflare",
                                                   host="web.example.com", port=443)})
        for name in ("web", "services/web"):
            with pytest.raises(Refused) as got:
                acts.add(name, loopback_port=server.port, ask=Never())
            assert got.value.reason == own.NO_INTERNET
    assert record.read().entries["services/web"].provider == "cloudflare"


def test_the_bare_name_of_an_own_server_needs_its_loopback_port(svc, tailscale, yes):
    with serving("any") as server:
        _recorded_web(yes, server)
        with pytest.raises(UsageError):
            acts.add("web", ask=Never())
        assert acts.add("web", loopback_port=server.port, ask=Never()).notes == [
            f"https://{HOST}:{server.port}/"]


def test_the_loopback_port_is_required_for_an_own_server_and_refused_for_a_package(
        alpha, svc, tailscale):
    with pytest.raises(UsageError):
        acts.add("services/web", ask=Never())
    with pytest.raises(UsageError):
        acts.add("alpha/gateway", loopback_port=5173, ask=Never())
    with pytest.raises(UsageError):
        acts.add("services/", loopback_port=5173, ask=Never())
    nothing_changed(tailscale)


# -- check 1: services and the service --------------------------------------------------------

@pytest.mark.parametrize("why, fix", [(own.NOT_INSTALLED, "moxi install services"),
                                      (own.TOO_OLD, "upgrade moxi-services")])
def test_no_services_or_one_too_old_refuses_only_an_own_add(alpha, tailscale, services, yes,
                                                            why, fix):
    services["why"] = why
    with pytest.raises(Refused) as got:
        add(5173, Never())
    assert why in got.value.reason and got.value.fix == fix
    nothing_changed(tailscale)
    assert acts.add("alpha/gateway", ask=yes).address is not None


@pytest.mark.parametrize("change, said", [
    (lambda f: f.drop("web"), "services has no service web"),
    (lambda f: f.add("web", kind="timer"), "is a timer, not a program that stays on"),
    (lambda f: f.add("web", is_here=False), "was added on another system"),
    (lambda f: f.fail(), "services can't say what services/web is"),
])
def test_a_service_that_cant_have_an_address_is_refused(svc, tailscale, change, said):
    change(svc)
    with pytest.raises(Refused) as got:
        add(5173, Never())
    assert said in got.value.reason
    nothing_changed(tailscale)


# -- check 2: the port isn't taken in Moxi -----------------------------------------------------

def test_a_port_a_declared_target_names_is_refused_recorded_or_not(alpha, svc, tailscale,
                                                                   yes):
    for _ in range(2):
        with pytest.raises(Refused) as got:
            add(8461, Never())
        assert got.value.reason == "port 8461 is alpha/gateway's, whose setting alpha port " \
                                   "names it"
        acts.add("alpha/gateway", ask=yes)
    assert "services/web" not in record.read().entries


def test_a_port_another_recorded_target_forwards_to_is_refused(svc, tailscale, yes):
    svc.add("api")
    with serving("any") as server:
        acts.add("services/api", loopback_port=server.port, ask=yes)
        with pytest.raises(Refused) as got:
            add(server.port, Never())
    assert "forwarded to by services/api" in got.value.reason


# -- check 3: Tailscale is ready ---------------------------------------------------------------

def test_tailscale_not_ready_names_the_persons_step(svc, tailscale):
    tailscale.edit(lambda s: s.update(status=status(BackendState="Stopped")))
    with serving("any") as server, pytest.raises(Refused) as got:
        add(server.port, Never())
    assert "Tailscale is not ready" in got.value.reason
    assert "the person's to do" in got.value.reason and got.value.fix == "tailscale up"
    nothing_changed(tailscale)


def test_no_tailscale_is_refused(svc, monkeypatch, tmp_path):
    from moxi_tunnel import tailscale as ts_

    monkeypatch.setattr(ts_, "find_binary", lambda: None)
    with serving("any") as server, pytest.raises(Refused) as got:
        add(server.port, Never())
    assert "Tailscale is not ready" in got.value.reason


# -- check 4: something answers on 127.0.0.1 ---------------------------------------------------

def test_nothing_answering_names_the_start(svc, tailscale):
    from local_servers import free_port

    with pytest.raises(Refused) as got:
        add(free_port(), Never())
    assert got.value.reason.startswith("nothing answers on 127.0.0.1:")
    assert "moxi services start web" in got.value.fix and "127.0.0.1" in got.value.fix
    nothing_changed(tailscale)


def test_a_server_on_ipv6_loopback_alone_answers_nothing(svc, tailscale):
    if not socket.has_ipv6:
        pytest.skip("this computer has no IPv6")
    try:
        ctx = serving("any", ("::1", socket.AF_INET6))
        server = ctx.__enter__()
    except OSError as exc:
        pytest.skip(f"this computer can't listen on ::1 ({exc})")
    try:
        with pytest.raises(Refused) as got:
            add(server.port, Never())
    finally:
        ctx.__exit__(None, None, None)
    assert got.value.reason.startswith("nothing answers on 127.0.0.1:")


# -- check 5: this computer alone --------------------------------------------------------------

def test_a_server_on_a_lan_address_too_is_refused(svc, tailscale, lan):
    with serving("any", ("127.0.0.1", socket.AF_INET), (lan, socket.AF_INET)) as server, \
            pytest.raises(Refused) as got:
        add(server.port, Never())
    assert got.value.reason == (f"port {server.port} also answers on {lan}, so other devices "
                                "can open it with no yes")
    assert got.value.fix == "have services/web listen on 127.0.0.1 only, and restart it"
    nothing_changed(tailscale)


def test_a_server_on_every_interface_is_refused(svc, tailscale, lan):
    with serving("any", ("0.0.0.0", socket.AF_INET)) as server, \
            pytest.raises(Refused) as got:
        add(server.port, Never())
    assert "also answers on" in got.value.reason
    nothing_changed(tailscale)


def test_a_port_number_tailscale_serves_leaves_out_only_its_own_addresses(svc, tailscale,
                                                                          lan, yes):
    with serving("any", ("0.0.0.0", socket.AF_INET)) as server:
        tailscale.foreign(server.port)
        tailscale.edit(lambda s: s["status"]["Self"].update(TailscaleIPs=["100.64.0.9"]))
        with pytest.raises(Refused):
            add(server.port, Never())
        tailscale.edit(lambda s: s["status"]["Self"].update(TailscaleIPs=[lan]))
        assert add(server.port, yes).address is not None


def test_tailscales_addresses_count_where_it_doesnt_serve_the_port(svc, tailscale, lan):
    with serving("any", ("0.0.0.0", socket.AF_INET)) as server:
        tailscale.edit(lambda s: s["status"]["Self"].update(TailscaleIPs=[lan]))
        with pytest.raises(Refused) as got:
            add(server.port, Never())
    assert "also answers on" in got.value.reason


def test_the_computers_addresses_leave_out_loopback():
    found = REAL_ADDRESSES()
    assert all(not a.startswith("127.") and a.partition("%")[0] != "::1" for a in found)


class Slow:
    """A stand-in for one try of an address that is held until the test lets it go, and
    keeps the threads it ran on so that the test can wait for each to end."""

    def __init__(self, fast: dict | None = None):
        self.go = threading.Event()
        self.threads: list[threading.Thread] = []
        self.fast = fast or {}

    def __call__(self, address, port, deadline):
        if address in self.fast:
            return self.fast[address]
        self.threads.append(threading.current_thread())
        self.go.wait(10)
        return True

    def end(self) -> None:
        self.go.set()
        for thread in self.threads:
            thread.join(10)
        assert not any(thread.is_alive() for thread in self.threads)


def test_the_tries_elsewhere_take_a_second_at_most(monkeypatch):
    slow = Slow()
    monkeypatch.setattr(probe, "_takes", slow)
    monkeypatch.setattr(probe, "addresses", lambda: ["127.0.0.2", "127.0.0.3"])
    start = time.monotonic()
    try:
        with pytest.raises(probe.Incomplete) as got:
            probe.elsewhere(5173)
        took = time.monotonic() - start
    finally:
        slow.end()
    assert probe.ELSEWHERE_S <= took < probe.ELSEWHERE_S + 0.25
    assert "127.0.0.2, 127.0.0.3" in got.value.reason and got.value.fix == probe.INCOMPLETE_FIX


def test_addresses_that_cant_be_listed_refuse_with_the_next_step(monkeypatch):
    import psutil

    def broken():
        raise PermissionError(13, "denied")

    monkeypatch.setattr(psutil, "net_if_addrs", broken)
    monkeypatch.setattr(probe, "addresses", REAL_ADDRESSES)
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert "addresses can't be listed" in got.value.reason
    assert got.value.fix == probe.INCOMPLETE_FIX


@pytest.mark.parametrize("address", ["fe80::1", "fe80::1%no-such-interface"])
def test_a_link_local_address_whose_interface_cant_be_found_refuses(monkeypatch, address):
    monkeypatch.setattr(probe, "_takes", lambda a, p, deadline: False)
    monkeypatch.setattr(probe, "addresses", lambda: ["127.0.0.2", address])
    with pytest.raises(probe.Incomplete) as got:
        probe.elsewhere(5173)
    assert f"address {address} can't be found" in got.value.reason


class Nic(NamedTuple):
    family: int
    address: str
    netmask: str | None = None
    broadcast: str | None = None
    ptp: str | None = None


def test_on_windows_a_link_local_address_takes_its_interfaces_index(monkeypatch):
    import psutil

    monkeypatch.setattr(psutil, "net_if_addrs", lambda: {
        "Ethernet 2": [Nic(socket.AF_INET6, "fe80::1"), Nic(socket.AF_INET, "192.0.2.7")],
        "Wi-Fi": [Nic(socket.AF_INET6, "fe80::2")]})
    monkeypatch.setattr(probe.sys, "platform", "win32")
    monkeypatch.setattr(probe, "_windows_indexes", lambda: {"Ethernet 2": 7})
    found = REAL_ADDRESSES()
    assert found == ["fe80::1%7", "192.0.2.7", "fe80::2"]
    assert probe.sockaddr(found[0], 80) == ("fe80::1", 80, 0, 7)
    assert probe.sockaddr(found[2], 80) is None  # no index: check 5 refuses


def test_every_address_is_tried_at_once_however_many(monkeypatch):
    many = [f"127.0.1.{n}" for n in range(1, 41)]
    slow = Slow(fast={many[-1]: True})
    monkeypatch.setattr(probe, "_takes", slow)
    monkeypatch.setattr(probe, "addresses", lambda: many)
    try:
        assert probe.elsewhere(5173) == many[-1]
    finally:
        slow.end()


def test_a_refused_or_unreachable_address_counts_as_tried(monkeypatch):
    monkeypatch.setattr(probe, "addresses", lambda: ["127.0.0.2", "127.0.0.3"])
    monkeypatch.setattr(probe, "_takes", lambda a, p, deadline: probe.TRIED)
    assert probe.elsewhere(5173) is None
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert probe._takes("127.0.0.1", port, time.monotonic() + 1) is probe.TRIED


def test_tailscales_addresses_are_left_out_as_ips_not_as_text(monkeypatch):
    seen = []
    monkeypatch.setattr(probe, "_takes", lambda a, p, deadline: seen.append(a) or False)
    monkeypatch.setattr(probe, "addresses", lambda: ["fd7a:115c:a1e0::1", "127.0.0.2"])
    assert probe.elsewhere(5173, skip=["FD7A:115C:A1E0:0:0:0:0:0001"]) is None
    assert seen == ["127.0.0.2"]


def test_a_server_on_127_0_0_1_alone_passes(svc, tailscale, yes):
    with serving("any") as server:
        got = add(server.port, yes)
    assert got.address.url.startswith(f"https://{HOST}:")
    assert got.notes == [got.address.url]


# -- check 6: section 4's two requests ---------------------------------------------------------

def refusal(kind: str) -> Refused | None:
    with serving(kind) as server:
        return probe.name_refused(server.port, "services/web", HOST, 5173)


def test_a_server_that_refuses_the_name_is_refused_with_what_it_said(svc, tailscale):
    with serving("vite") as server, pytest.raises(Refused) as got:
        add(server.port, Never())
    reason = got.value.reason
    assert reason.startswith(f"services/web answers here, but refuses the name {HOST} "
                             "(403), so it wouldn't open on your devices. It said: ")
    said = reason.split("It said: ", 1)[1]
    assert "<" not in said and "\x07" not in said and "\n" not in said
    assert f'add "{HOST}" to `server.allowedHosts` in vite.config.js' in said
    assert got.value.fix == ("allow that name in the server's own settings, restart it and "
                             "run this again")
    nothing_changed(tailscale)


def test_it_said_is_at_most_300_characters():
    assert len(probe.said(b"<p>" + b"x" * 1000 + b"</p>")) == probe.SAID_CHARS


def test_a_server_that_drops_the_name_reads_as_no_answer():
    got = refusal("drop")
    assert got is not None and f"refuses the name {HOST} (no answer)" in got.reason


@pytest.mark.parametrize("kind", ["any", "401"])
def test_a_server_that_answers_both_alike_passes(kind):
    assert refusal(kind) is None


def test_a_404_then_a_403_is_refused():
    got = refusal("404-403")
    assert got is not None and "(403)" in got.reason


def test_a_server_that_speaks_only_https_is_refused():
    got = refusal("tls")
    assert got is not None and got.reason == "services/web speaks HTTPS only"
    assert got.fix == ("have it serve plain HTTP on 127.0.0.1; the address itself is HTTPS")


def test_a_port_that_speaks_no_http_is_refused():
    with serving("not-http") as server:
        got = probe.name_refused(server.port, "services/web", HOST, 5173)
    assert got is not None
    assert got.reason == f"port {server.port} answers, but isn't a web server's"


def test_a_server_that_never_answers_is_refused_after_its_wait(monkeypatch):
    monkeypatch.setattr(probe, "PAGE_S", 0.3)
    got = refusal("silent")
    assert got is not None and got.reason == "services/web is there but gave no page in 0.3 seconds"
    assert "still building its first page" in got.fix


@contextlib.contextmanager
def dripping(head: bytes, drip: bytes):
    """A server on 127.0.0.1 that sends `head` at once, then `drip` a byte at a time for
    five seconds at most, until the test ends."""
    done = threading.Event()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)

    def serve():
        conn, _ = listener.accept()
        with conn:
            conn.recv(4096)
            conn.sendall(head)
            end = time.monotonic() + 5
            for byte in itertools.cycle(drip):
                if done.wait(0.02) or time.monotonic() > end:
                    break
                try:
                    conn.sendall(bytes([byte]))
                except OSError:
                    break

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield listener.getsockname()[1]
    finally:
        done.set()
        thread.join(10)
        listener.close()
        assert not thread.is_alive()


def test_an_answer_that_comes_a_byte_at_a_time_has_its_wait_in_all():
    with dripping(b"HTTP/1.1 200 OK\r\n", b"X-Slow: yes\r\n") as port:
        start = time.monotonic()
        got = probe.ask_page(port, "127.0.0.1", timeout_s=0.5)
        took = time.monotonic() - start
    assert got.timed_out and got.status is None
    assert took < 1.0


def test_the_status_decides_and_a_body_that_never_ends_isnt_read():
    with dripping(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n", b"<p>x</p>") as port:
        start = time.monotonic()
        got = probe.ask_page(port, "127.0.0.1", timeout_s=3.0)
        took = time.monotonic() - start
    assert got.status == 200 and got.body == b""
    assert took < 1.0


def test_a_refusals_words_are_read_inside_the_same_wait():
    with dripping(b"HTTP/1.1 403 X\r\n\r\nnot allowed", b" and so on") as port:
        start = time.monotonic()
        got = probe.ask_page(port, "127.0.0.1", timeout_s=0.5, sample=lambda status: True)
        took = time.monotonic() - start
    assert got.status == 403 and got.body.startswith(b"not allowed")
    assert took < 1.0


def test_the_second_request_names_the_address_as_a_browser_would():
    assert probe.host_header(HOST, 5173) == f"{HOST}:5173"
    assert probe.host_header(HOST, 443) == HOST


def test_no_redirect_is_followed():
    import http.server
    import threading

    seen = []

    class Moved(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 -- the protocol's name
            seen.append(self.path)
            self.send_response(302)
            self.send_header("Location", "/elsewhere")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Moved)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert probe.name_refused(server.server_address[1], "services/web", HOST, 5173) is None
    finally:
        server.shutdown()
        server.server_close()
    assert seen == ["/", "/"]


# -- the person's request ----------------------------------------------------------------------

@pytest.fixture
def other(person, launcher):
    from fake_launcher import FakeLauncher

    person["answer"] = False
    launcher["api"] = FakeLauncher()
    return launcher["api"]


def test_the_request_holds_section_twos_words_and_the_off_line_beside_it(svc, tailscale,
                                                                          other, capsys):
    svc.add("web", is_on=False, command="npm run dev", cwd="/home/you/app")
    with serving("any") as server:
        code, out, err = run(capsys, "add", "services/web", "--loopback-port",
                             str(server.port))
    assert code == 75
    words = other.only()["words"].splitlines()
    url = f"https://{HOST}:{server.port}/"
    assert words == [
        "Open the web server services/web on your own devices?",
        "It runs: npm run dev, in /home/you/app",
        f"Address: {url} (to 127.0.0.1:{server.port} on this computer)",
        "Moxi adds no sign-in. Every device your Tailscale network lets reach this computer "
        "can open it and use whatever the server offers, until it is taken off: moxi "
        "tunnel remove services/web",
        words[4]]
    assert "Certificate Transparency" in words[4]
    assert "moxi services enable web asks for that" in out
    assert "enable" not in other.only()["words"]
    assert other.only()["command"] == ("moxi", "tunnel", "add", "services/web",
                                       "--loopback-port", str(server.port))
    nothing_changed(tailscale)


def test_the_digest_holds_the_services_created_time(svc, tailscale, other, capsys):
    with serving("any") as server:
        run(capsys, "add", "services/web", "--loopback-port", str(server.port))
        first = other.only()
        other.answer("r1", "allowed")
        svc.add("web")  # removed and added again: the same words, another created time
        code, out, err = run(capsys, "add", "services/web", "--loopback-port",
                             str(server.port), "--request", "r1")
    assert code == 3 and "has changed since the person said yes" in err
    assert first["words"] == other.requests["r1"]["words"]
    nothing_changed(tailscale)


def test_turning_the_service_on_between_the_request_and_the_yes_keeps_the_yes(
        svc, tailscale, other, capsys):
    svc.add("web", is_on=False, created="2026-12-31T00:00:00.000000Z")
    with serving("any") as server:
        run(capsys, "add", "services/web", "--loopback-port", str(server.port))
        other.answer("r1", "allowed")
        svc.add("web", is_on=True, created="2026-12-31T00:00:00.000000Z")
        code, out, err = run(capsys, "add", "services/web", "--loopback-port",
                             str(server.port), "--request", "r1")
    assert code == 0, err
    assert out.splitlines()[-1] == f"https://{HOST}:{server.port}/"
    assert record.read().entries["services/web"].service_created == \
        "2026-12-31T00:00:00.000000Z"


def test_the_checks_run_again_in_a_run_with_request(svc, tailscale, other, capsys):
    with serving("any") as server:
        run(capsys, "add", "services/web", "--loopback-port", str(server.port))
        other.answer("r1", "allowed")
        port = server.port
    code, out, err = run(capsys, "add", "services/web", "--loopback-port", str(port),
                         "--request", "r1")
    assert code == 3 and "nothing answers on 127.0.0.1" in err
    assert other.requests["r1"]["state"] == "allowed"
    nothing_changed(tailscale)


def test_words_longer_than_the_launcher_takes_ask_nothing(svc, tailscale, other, capsys):
    other.limit = 100
    with serving("any") as server:
        code, out, err = run(capsys, "add", "services/web", "--loopback-port",
                             str(server.port))
    assert code == 3 and other.requests == {}
    assert "moxi tunnel add services/web --loopback-port" in err


def test_the_checks_run_once_before_the_question_with_no_lock_held(svc, tailscale,
                                                                   monkeypatch, yes):
    from moxi_tunnel import locks

    calls = []
    real = own.probe_server

    def probing(*args, **kw):
        locks.none_held()
        calls.append(args)
        return real(*args, **kw)

    monkeypatch.setattr(own, "probe_server", probing)
    with serving("any") as server:
        add(server.port, yes)
    assert len(calls) == 1 and len(yes.asked) == 1


# -- under the locks ----------------------------------------------------------------------------

def test_the_service_is_read_again_under_the_core_lock(svc, tailscale, other, capsys):
    from moxi_tunnel import locks

    with serving("any") as server:
        run(capsys, "add", "services/web", "--loopback-port", str(server.port))
        other.answer("r1", "allowed")
        seen = []

        def on_read(name):
            seen.append(locks.holds_core())
            if locks.holds_core():
                svc.drop(name)  # a removal marked the row meanwhile

        svc.on_read = on_read
        code, out, err = run(capsys, "add", "services/web", "--loopback-port",
                             str(server.port), "--request", "r1")
    assert seen == [False, True]
    assert code == 3 and "services has no service web" in err
    assert other.requests["r1"]["state"] == "allowed"  # the yes was given back
    nothing_changed(tailscale)


def test_an_add_whose_port_changes_under_the_locks_refuses_and_asks_nothing_more(
        svc, tailscale, monkeypatch):
    calls = []
    real = own.probe_server

    def probing(*args, **kw):
        calls.append(kw["outside"])
        return real(*args, **kw)

    monkeypatch.setattr(own, "probe_server", probing)
    asked = []

    def taken_meanwhile(lines):
        asked.append(lines)
        tailscale.foreign(calls[0])  # another config takes the port while the person reads
        return True

    with serving("any") as server, pytest.raises(Busy) as got:
        add(server.port, taken_meanwhile)
    assert got.value.fix == "run it again"
    assert len(asked) == 1 and len(calls) == 1
    assert "services/web" not in record.read().entries


# -- the entry ----------------------------------------------------------------------------------

def test_the_entry_keeps_the_services_time_and_is_its_own_declaration(svc, tailscale, yes,
                                                                      capsys):
    with serving("any") as server:
        add(server.port, yes)
        entry = record.read().entries["services/web"]
        assert entry.service_created == svc.rows["web"].created
        assert entry.reach == "own-devices" and entry.target == server.port
        (state,) = acts.check("services", "web")
        assert state.check == "ok"
        code, out, err = run(capsys, "status")
    assert f"services/web  own-devices  tailnet  tailscale  on  https://{HOST}:" in out


def test_an_add_again_on_the_same_port_asks_nothing_and_prints_the_address(svc, tailscale,
                                                                           yes):
    with serving("any") as server:
        first = add(server.port, yes)
        calls = len(tailscale.changes())
        again = add(server.port, Never())
    assert again.notes == [first.address.url]
    assert len(tailscale.changes()) == calls


def test_an_entry_of_another_created_time_refuses_an_add(svc, tailscale, yes):
    with serving("any") as server:
        add(server.port, yes)
        svc.add("web")
        with pytest.raises(Refused) as got:
            add(server.port, Never())
    assert "earlier service of that name" in got.value.reason
    assert got.value.fix == "moxi tunnel remove services/web"


@pytest.mark.parametrize("port", [443, 8443, 10000])
def test_the_outside_port_skips_the_public_ports(port):
    from moxi_tunnel import ports

    assert ports.choose("own-devices", target=port, moxi={}, foreign={}).port == port + 1
    assert ports.choose("own-devices", target=port, port=port, moxi={}, foreign={}).port \
        == port


@pytest.mark.parametrize("port", [8443, 10000])
def test_the_public_ports_are_never_taken_without_port(svc, tailscale, yes, port):
    from local_servers import Server

    try:
        server = Server("any", [("127.0.0.1", socket.AF_INET)], port)
    except OSError as exc:
        pytest.skip(f"port {port} can't be listened on here ({exc})")
    try:
        got = add(port, yes)
    finally:
        server.close()
    assert got.address.port == port + 1


def test_the_person_asks_through_the_cli_with_the_command_words(svc, tailscale, yes):
    words = asking.command("add", "services/web", loopback_port=5173)
    assert words == ("moxi", "tunnel", "add", "services/web", "--loopback-port", "5173")
