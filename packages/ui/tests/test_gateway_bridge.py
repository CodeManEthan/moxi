"""The test kit's gateway mode and the phone bridge, with no browser: a gateway-mode shell
takes its hold where `moxi ui gateway pair` and `on` and the tunnel's `upstream()` find
it, the usual test environment takes none, and a phone paired over the bridge reaches the
fixture module's gateway routes and nothing else of it."""

from __future__ import annotations

import json
import socket
import ssl
import subprocess
import threading
import time

import pytest

from moxi import exit as codes

from moxi_dev.testing import PROC_WAIT_S
from moxi_ui.testing import phone as phone_module
from moxi_ui.testing.phone import HOST, PhoneBridge, gateway_shell, hold_port
from moxi_ui.testing.shell import shell_env

pytestmark = pytest.mark.timeout(120)


def _python(shell, code: str) -> str:
    """Run `code` in a process with the shell's environment; its stdout."""
    from moxi.paths import python

    done = subprocess.run([python(), "-P", "-c", code], env=shell.env, capture_output=True,
                          text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


#: `moxi <args>` with the person test holding in that process alone: no test has a
#: terminal of a person's own. Every command it starts takes the test as it is.
_AS_PERSON = ("import sys; from moxi import cli, terminal; terminal.person = lambda: True; "
              "sys.exit(cli.main(sys.argv[1:]))")


def _person_moxi(shell, *args: str) -> subprocess.CompletedProcess:
    """`shell.moxi(*args)` as the person at their own terminal runs it."""
    from moxi.paths import python

    return subprocess.run([python(), "-P", "-c", _AS_PERSON, *args], env=shell.env,
                          cwd=shell.home, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=60, check=False)


def _supervisor(shell) -> str:
    return _python(shell, "from moxi.units import backend; print(backend())")


def test_the_mode_sets_no_locator_and_keeps_every_root_under_the_home(tmp_path):
    env = shell_env(tmp_path, gateway=True)
    # The anchor's stand-in moves no root: it keeps the terminal record off the account;
    # nor does the test kit's run name.
    assert sorted(key for key in env if key.startswith("MOXI_")) == [
        "MOXI_ANCHOR_HOME", "MOXI_TEST_RUN_PID"]
    assert env["PYTEST_CURRENT_TEST"]
    assert env["PATH"].split(__import__("os").pathsep)[0] == str(tmp_path / "bin")
    assert "MOXI_HOME" in shell_env(tmp_path)
    for name in ("MOXI_UI_HOME", "MOXI_TUNNEL_STATE_HOME", "MOXI_UI_RUNTIME_DIR"):
        with pytest.raises(ValueError, match="locator"):
            shell_env(tmp_path, extra={name: "x"}, gateway=True)
        assert shell_env(tmp_path, extra={name: "x"})[name] == "x"
    for name in ("MOXI_HOME", "PYTEST_CURRENT_TEST"):
        with pytest.raises(ValueError, match="can't set"):
            shell_env(tmp_path, extra={name: "x"}, gateway=True)


def test_in_gateway_mode_the_shell_takes_its_hold_where_pair_and_upstream_look(
        tmp_path_factory, fixture_site):
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site])
    try:
        port = shell.gateway_port
        hold = json.loads((shell.runtime_dir("ui") / "gateway.hold").read_text())
        assert hold == {"pid": shell.info.pid, "port": port}
        # Every root is under the shell's home, and no module has a locator variable.
        assert shell.runtime_dir("ui").is_relative_to(shell.home)
        assert shell.state_dir("tunnel").is_relative_to(shell.home)
        done = shell.moxi("ui", "gateway", "pair")
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"https://{HOST}/pair?n=" in done.stdout
        said = _python(shell, "from moxi_ui.tunnel import upstream; print(upstream())")
        assert said == f"http://127.0.0.1:{port}"
        # The stand-ins come first: no real provider runs under the shell.
        found = _python(shell, "import shutil; print(shutil.which('cloudflared'))")
        assert found.startswith(str(shell.home / "bin"))
    finally:
        shell.stop()


def test_on_in_gateway_mode_passes_and_writes_no_unit(tmp_path_factory, fixture_site):
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site], enabled=False)
    try:
        found = _supervisor(shell)
        if found != "None":
            pytest.skip(f"the core finds {found} under the kit's environment, so `on` "
                        "would apply the shell's unit there; the kit "
                        "refuses that call, so `on` isn't run on this system")
        done = _person_moxi(shell, "ui", "gateway", "enable")
        assert done.returncode == 0, done.stdout + done.stderr
        assert f"the gateway is on at https://{HOST}" in done.stdout
        assert "no supervisor on this system" in done.stdout
        units = [path for path in shell.home.rglob("*")
                 if path.suffix in (".service", ".socket", ".plist")]
        assert units == []
        # A run with no terminal isn't the person's: the child decides, and its code is
        # the command's. The gateway is off all the same.
        done = shell.moxi("ui", "gateway", "disable")
        assert done.returncode == codes.REFUSED, done.stdout + done.stderr
        assert "the gateway is off" in done.stdout
        # The whole command for the person, not only the child's own error name.
        assert ("To remove it, run this at your own terminal: moxi tunnel remove ui/gateway"
                in done.stdout.splitlines())
    finally:
        shell.stop()


def test_on_from_a_run_that_is_not_the_persons_is_refused_and_turns_nothing_on(
        tmp_path_factory, fixture_site):
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site], enabled=False)
    try:
        config = shell.config_file("ui")
        before = config.read_bytes()
        done = shell.moxi("ui", "gateway", "enable")
        assert done.returncode == 3, done.stdout + done.stderr
        # The core's own refusal, with services installed or not, then the way that works.
        assert "Turning a daemon on is for the operator, at their own terminal." in done.stderr
        assert "moxi services enable" not in done.stderr
        assert "`moxi ui gateway enable` at their own terminal" in done.stderr
        assert config.read_bytes() == before
    finally:
        shell.stop()


def test_a_port_another_program_takes_before_the_shell_binds_it_gets_another(
        tmp_path_factory, fixture_site, monkeypatch):
    """Another program binds the port the kit picked before the shell does: the shell
    removes its tunnel entry, so the kit starts it again on another port, where it holds
    with its address and a phone can pair."""
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        first = [taken.getsockname()[1]]
        pick = phone_module.free_port
        monkeypatch.setattr(phone_module, "free_port", lambda: first.pop() if first else pick())
        shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site])
        try:
            assert shell.gateway_port != taken.getsockname()[1]
            status, data = shell.session().post("/m/ui/api/gateway/pair")
            assert status == 200, data
        finally:
            shell.stop()


def test_the_usual_test_env_takes_no_hold(tmp_path_factory, fixture_site):
    home = tmp_path_factory.mktemp("usual")
    shell = gateway_shell(home, [fixture_site], start=False)
    shell.env = shell_env(home, [fixture_site])  # TestShell's usual environment
    shell.start()
    try:
        time.sleep(3)  # past the gateway's first tick
        assert hold_port(shell) is None
        with __import__("socket").socket() as free:
            free.bind(("127.0.0.1", shell.gateway_port))  # the port stays free
        # Its config lives under its own MOXI_HOME, where the gateway's switch is off.
        assert not any("takes no hold" in line for line in shell.stderr())
    finally:
        shell.stop()


@pytest.fixture(scope="module")
def phone(tmp_path_factory, fixture_site):
    shell = gateway_shell(tmp_path_factory.mktemp("gw"), [fixture_site])
    bridge = PhoneBridge(shell.home, shell.gateway_port).start()
    try:
        yield shell, bridge.pair(shell)
    finally:
        bridge.stop()
        shell.stop()


def test_the_phone_reaches_the_fixtures_gateway_read_with_its_marks_changed(phone):
    shell, session = phone
    status, data = session.get("/m/fixture/api/phone")
    assert status == 200
    assert data["secret"] is None and data["rows"][0]["token"] is None
    assert data["file"].startswith("@h/") and data["file"].endswith("/phone.txt")
    assert data["rows"][0]["where"].startswith("@h/") and data["rows"][0]["name"] == "one"
    status, desk = shell.session().get("/m/fixture/api/phone")
    assert status == 200 and desk["secret"] == "the fixture's secret"
    assert desk["count"] == data["count"]


def test_the_phone_reaches_nothing_else_of_the_fixture(phone):
    _, session = phone
    for path in ("/m/fixture/api/summary", "/m/fixture/api/events",
                 "/m/fixture/api/job?job=j1"):
        assert session.get(path)[0] == 404, path
    for path in ("/m/fixture/api/add", "/m/fixture/api/confirm", "/m/fixture/api/phone-act"):
        assert session.post(path, {"by": 1})[0] == 404, path
    assert session.get("/m/fixture/api/phone-job?job=p1") == (200, {"job": "p1",
                                                                    "state": "unknown"})
    # The endpoint is TCP, so the phone's acts aren't mounted: every act path is a 404.
    for path, body in (("/gw/act/prepare", {"module": "fixture", "path": "/api/phone-act",
                                            "body": {}}),
                       ("/gw/act/commit", {"act": "a" * 43})):
        assert session.post(path, body)[0] == 404, path
    assert session.get("/gw/act/state?act=" + "a" * 43)[0] == 404


def test_the_document_says_the_acts_are_off_on_tcp(phone):
    _, session = phone
    status, headers, body = session.request("GET", "/", headers={
        "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "none"})
    assert status == 200, body
    assert b'data-gateway-acts="off"' in body and b'data-gateway-reason="tcp"' in body


def test_a_desk_and_a_phone_stream_share_one_upstream_and_only_the_phones_is_redacted(phone):
    shell, session = phone
    streams = shell.state_dir("fixture") / "streams"
    path = "/m/ui/api/push?topics=fixture.phone"
    with shell.session().stream(path) as desk, session.stream(path) as mine:
        assert desk.status == 200 and mine.status == 200
        _, seen = desk.until(lambda name, data: name == "fixture.phone")
        _, got = mine.until(lambda name, data: name == "fixture.phone")
        assert seen["secret"] == "the fixture's secret" and seen["file"].endswith("phone.txt")
        assert got["secret"] is None and got["file"].startswith("@h/")
        assert len(streams.read_text().splitlines()) == 1


def _echo(listener: socket.socket) -> None:
    """Serve one connection on `listener`: send back what it reads until it ends."""
    sock, _ = listener.accept()
    with sock:
        try:
            while data := sock.recv(65536):
                sock.sendall(data)
        except OSError:
            pass


@pytest.mark.parametrize("end", ["cut", "stop"])
def test_cut_and_stop_leave_a_connections_sockets_to_the_thread_that_serves_it(
        tmp_path, monkeypatch, end):
    # A socket closed by `cut` or `stop` frees its number for the next connection the bridge
    # accepts while a pump may still be about to read it. So they only end a connection,
    # and its serving thread closes its sockets once both directions have stopped. Every
    # close from another thread is held here until the test lets it go, so the sockets
    # are read while the serving threads wait to close them.
    from moxi_ui.testing import phone as bridge_code

    caller = threading.current_thread()
    release, lock, waiting = threading.Event(), threading.Lock(), []
    close = bridge_code._close

    def held_close(sock):
        if threading.current_thread() is not caller:
            with lock:
                waiting.append(sock)
            release.wait(10)
        close(sock)

    monkeypatch.setattr(bridge_code, "_close", held_close)
    upstream = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=_echo, args=(upstream,), daemon=True).start()
    client = None
    try:
        with PhoneBridge(tmp_path, upstream.getsockname()[1]) as bridge:
            # Through both listeners: the proxy's CONNECT, then TLS to the terminator.
            raw = socket.create_connection(("127.0.0.1", bridge.proxy_port), timeout=10)
            raw.sendall(f"CONNECT {HOST}:443 HTTP/1.1\r\nHost: {HOST}:443\r\n\r\n".encode())
            head = b""
            while b"\r\n\r\n" not in head:
                part = raw.recv(4096)
                assert part, head
                head += part
            assert head.startswith(b"HTTP/1.1 200"), head
            context = ssl.create_default_context(cafile=str(bridge.ca_file))
            client = context.wrap_socket(raw, server_hostname=HOST)
            client.sendall(b"ping")
            got = b""
            while len(got) < 4:
                part = client.recv(4)
                assert part, got
                got += part
            assert got == b"ping"
            # The proxy's client and its socket to the terminator, the terminator's TLS
            # socket and its socket to the upstream (the raw socket TLS wrapped is detached).
            live = [sock for sock in bridge._open if sock.fileno() != -1]
            assert len(live) == 4

            getattr(bridge, end)()
            # Both connections' pumps stop, and each serving thread comes to close.
            deadline = time.monotonic() + PROC_WAIT_S
            while len(waiting) < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            assert len(waiting) >= 2
            assert [sock for sock in live if sock.fileno() == -1] == []

            release.set()
            deadline = time.monotonic() + PROC_WAIT_S
            while any(sock.fileno() != -1 for sock in live) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert [sock for sock in live if sock.fileno() != -1] == []
    finally:
        release.set()
        if client is not None:
            client.close()
        upstream.close()


class _HeldTab:
    """A page as Chromium's is while a load of the tab is held: the takeover never comes,
    so each wait runs out at its timeout, and a read of the document answers only when the
    load ends, `held_s` on, or at a wait's timeout if that comes first. The load's start
    shows to `framenavigated` during the wait."""

    def __init__(self, held_s: float):
        from types import SimpleNamespace

        self.until = time.monotonic() + held_s
        self.main_frame = SimpleNamespace(url="https://gw.moxi.test/m/ui/held")
        self.handlers: dict[str, list] = {}

    def on(self, event, handler):
        self.handlers.setdefault(event, []).append(handler)

    def remove_listener(self, event, handler):
        self.handlers[event].remove(handler)

    def _held(self, timeout_ms=None):
        wait = self.until - time.monotonic()
        if timeout_ms is not None and timeout_ms / 1000 < wait:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

            time.sleep(timeout_ms / 1000)
            raise PlaywrightTimeoutError(f"Timeout {timeout_ms}ms exceeded.")
        time.sleep(max(0, wait))

    def wait_for_function(self, expression, *, arg=None, polling=None, timeout=None):
        if expression == phone_module._STEP:
            for handler in self.handlers.get("framenavigated", []):
                handler(self.main_frame)
        self._held(timeout)
        raise AssertionError("the held load answered a predicate")

    def evaluate(self, expression, arg=None):
        self._held()
        return {"by": None, "controller": None, "ready": "complete", "url": "", "title": "",
                "taken": [], "workers": None}


def test_a_failed_loaded_by_reads_the_tab_for_its_message_within_a_bound_of_its_own():
    # A tab whose load is held doesn't answer a read until the load ends. The failure comes
    # at its deadline and the read's bound, says the tab didn't answer, and keeps what the
    # page's events showed.
    started = time.monotonic()
    with pytest.raises(AssertionError) as failed:
        phone_module.loaded_by(_HeldTab(held_s=15), timeout_ms=200)
    took = time.monotonic() - started
    assert took < (200 + phone_module.LOAD_READ_MS) / 1000 + 2, took
    said = str(failed.value)
    assert "wasn't installed and activated within 200 ms" in said
    assert f"didn't answer a read of its document within {phone_module.LOAD_READ_MS} ms" in said
    assert "the tab showed https://gw.moxi.test/m/ui/held" in said
