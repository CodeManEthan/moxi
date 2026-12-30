"""The door takes reports in under a key, on a local port, and gives nothing out."""

import base64
import http.client
import json
import os
import socket
import sys
import threading
from contextlib import ExitStack
from queue import Queue

import pytest

from moxi import terminal
from moxi_tracker import answers, cli, doctor, door, keys, reports, settings, store

LIMITS = {"accuracy_max_m": 200, "driving_end_s": 180, "driving_speed_mps": 7}


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


def add_key(name, *options):
    change = keys.KeyAdd(name, keys.facts(None), take=False)
    if options:
        change = keys.KeyAdd(name, keys.facts(options[0]), take="--take" in options)
    with store.changing() as conn:
        change.apply(conn)
    return change.key


@pytest.fixture
def listener():
    clock = Clock()
    server = door.Door(0, keys_fresh_s=0, clock=clock)
    server.test_clock = clock
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server
    server.shutdown()
    thread.join()
    server.server_close()


def call(server, body=None, *, key=None, basic=None, method="POST", path="/", headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=10)
    sent = dict(headers or {})
    if key is not None:
        sent["Authorization"] = f"Bearer {key}"
    if basic is not None:
        sent["Authorization"] = "Basic " + base64.b64encode(f"phone:{basic}".encode()).decode()
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    try:
        conn.request(method, path, body=data, headers=sent)
        answer = conn.getresponse()
        return answer.status, answer.read(), dict(answer.getheaders())
    finally:
        conn.close()


def stored_reports():
    with store.reading() as conn:
        return store.read_reports(conn)


def test_a_valid_key_stores_the_report_and_gets_an_empty_list(listener):
    key = add_key("phone")
    status, body, headers = call(listener, {"at": 100, "asleep": False}, key=key)
    assert (status, body) == (200, b"[]")
    assert "Server" not in headers or "Python" not in headers["Server"]
    status, body, _ = call(listener, [{"at": 200, "driving": True}, {"at": 300}], basic=key)
    assert (status, body) == (200, b"[]")
    saved = stored_reports()
    assert [item.report.at for item in saved] == [100, 200, 300]
    assert {item.sender for item in saved} == {"phone"}
    assert all(item.counts == frozenset(reports.FACTS) for item in saved)
    with store.reading() as conn:
        key_row, = keys.read_keys(conn)
    assert key_row.last_report is not None


def test_owntracks_messages_are_mapped_and_other_types_are_dropped(listener):
    key = add_key("phone")
    location = {"_type": "location", "tst": 700, "lat": 20, "lon": 10, "acc": 30, "vel": 36}
    assert call(listener, location, basic=key)[:2] == (200, b"[]")
    assert call(listener, {"_type": "location", "tst": 710, "lat": 20, "lon": 10, "acc": 30,
                           "vel": -1}, basic=key)[:2] == (200, b"[]")
    transition = {"_type": "transition", "event": "leave", "desc": "station", "tst": 800}
    assert call(listener, transition, basic=key)[:2] == (200, b"[]")
    for other in ("status", "waypoint", "lwt", "card", "encrypted"):
        assert call(listener, {"_type": other, "tst": 900}, basic=key)[:2] == (200, b"[]")
    first, second, third = (item.report for item in stored_reports())
    assert first == reports.Report(700, lat=20, lon=10, accuracy_m=30, speed_mps=10)
    assert second.speed_mps is None
    assert third == reports.Report(800, event="leave", place="station")


def test_a_key_gives_only_the_facts_it_was_added_for(listener):
    tablet = add_key("tablet", "asleep")
    phone = add_key("phone", "place,driving")
    fix = {"at": 100, "lat": 10, "lon": 10, "accuracy_m": 5, "event": "at", "place": "cabin",
           "driving": True, "asleep": True}
    assert call(listener, fix, key=tablet)[0] == 200
    facts = answers.replay(stored_reports(), {}, LIMITS).facts
    assert facts["place"] is None and facts["driving"] is None
    assert facts["asleep"].value is True
    assert answers.newest_fix(stored_reports(), 200) is None

    assert call(listener, {**fix, "at": 200, "place": "station", "asleep": False}, key=phone)[0] == 200
    facts = answers.replay(stored_reports(), {}, LIMITS).facts
    assert (facts["place"].value, facts["driving"].value) == ("station", True)
    assert facts["asleep"].value is True


def test_moving_a_fact_to_another_key_leaves_the_past_as_it_was(listener, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    tablet = add_key("tablet")
    assert call(listener, {"at": 100, "asleep": True}, key=tablet)[0] == 200
    assert cli.main(["key", "add", "phone", "--gives", "asleep,place"]) == 2
    assert "asleep comes from the key 'tablet'" in capsys.readouterr().err
    assert cli.main(["key", "add", "phone", "--gives", "asleep,place", "--take", "--json"]) == 0
    added = json.loads(capsys.readouterr().out)
    assert added["took"] == {"place": "tablet", "asleep": "tablet"}
    assert call(listener, {"at": 200, "asleep": False}, key=tablet)[0] == 200
    assert call(listener, {"at": 300, "asleep": False}, key=added["key"])[0] == 200
    first, second, third = stored_reports()
    assert first.counts == frozenset(reports.FACTS)
    assert second.counts == frozenset({"driving"})
    assert third.counts == frozenset({"place", "asleep"})
    history = answers.replay(stored_reports(), {}, LIMITS, until=250)
    assert history.facts["asleep"].value is True


def test_calls_without_a_valid_key_share_one_budget_and_keep_no_key_out(listener):
    key = add_key("phone")
    for index in range(door.NO_KEY_CALLS_MAX):
        wrong = {"key": f"wrong-{index}"} if index % 2 else {}
        status, body, headers = call(listener, {"at": 1}, **wrong)
        assert (status, body) == (401, b"")
    status, body, headers = call(listener, b"x" * 4096, key="another wrong key")
    assert (status, body, headers["Retry-After"]) == (429, b"", "60")
    assert call(listener, {"at": 1})[0] == 429
    assert call(listener, {"at": 5}, key=key)[:2] == (200, b"[]")
    listener.test_clock.now += 61
    assert call(listener, {"at": 1})[0] == 401
    assert [item.report.at for item in stored_reports()] == [5]


def test_idle_connections_fill_and_release_the_door_cap(monkeypatch):
    started = Queue()
    finished = Queue()
    run = door.Door.process_request_thread

    def watch(server, request, client_address):
        started.put(client_address)
        try:
            run(server, request, client_address)
        finally:
            finished.put(client_address)

    monkeypatch.setattr(door.Door, "process_request_thread", watch)
    server = door.Door(0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        key = add_key("phone")
        with ExitStack() as clients:
            for _ in range(32):
                clients.enter_context(socket.create_connection(("127.0.0.1", server.port), 3))
                started.get(timeout=3)
            with socket.create_connection(("127.0.0.1", server.port), 3) as extra:
                with http.client.HTTPResponse(extra) as answer:
                    answer.begin()
                    assert (answer.status, answer.read(), answer.getheader("Retry-After")) == (
                        429, b"", "1")
            assert started.empty()
        for _ in range(32):
            finished.get(timeout=3)
        assert call(server, {"at": 1}, key=key)[:2] == (200, b"[]")
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_each_key_has_a_budget_of_its_own(listener):
    busy = add_key("busy", "asleep")
    quiet = add_key("quiet", "place")
    for _ in range(door.KEY_CALLS_MAX):
        assert listener.admit(busy)[2] == 0
    listener.test_clock.now += 20
    status, body, headers = call(listener, {"at": 1}, key=busy)
    assert (status, body, headers["Retry-After"]) == (429, b"", "40")
    assert call(listener, {"at": 2}, key=quiet)[0] == 200
    listener.test_clock.now += 41
    assert call(listener, {"at": 3}, key=busy)[0] == 200
    assert [item.report.at for item in stored_reports()] == [2, 3]


def test_the_door_has_one_route_and_reads_nothing_out(listener):
    key = add_key("phone")
    assert call(listener, {"at": 1}, key=key)[0] == 200
    for method in ("GET", "PUT", "DELETE", "HEAD", "OPTIONS", "PATCH"):
        assert call(listener, method=method, key=key)[:2] == (405, b"")
    assert call(listener, {"at": 1}, key=key, path="/reports")[:2] == (404, b"")
    assert call(listener, {"at": 2}, key=key, path="/?source=phone")[:2] == (200, b"[]")
    assert call(listener, method="GET")[:2] == (401, b"")
    assert call(listener, b"not json", key=key)[:2] == (400, b"")
    assert call(listener, {"at": "soon"}, key=key)[:2] == (400, b"")
    assert call(listener, [{"at": 3}, {"lat": 1}], key=key)[:2] == (400, b"")
    assert call(listener, [{"at": 1}] * (door.REPORTS_MAX + 1), key=key)[:2] == (400, b"")
    assert call(listener, [{"at": 4}] * door.REPORTS_MAX, key=key)[:2] == (200, b"[]")
    oversized = {"Content-Length": str(door.BODY_MAX_BYTES + 1)}
    assert call(listener, key=key, headers=oversized)[:2] == (413, b"")
    assert len(stored_reports()) == 2 + door.REPORTS_MAX


def test_a_removed_key_is_no_key(listener, monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    key = add_key("phone")
    assert call(listener, {"at": 1}, key=key)[0] == 200
    assert cli.main(["key", "remove", "phone", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"removed": 1}
    assert call(listener, {"at": 2}, key=key)[:2] == (401, b"")
    assert len(stored_reports()) == 1


def test_a_key_removed_after_the_check_stores_nothing(listener):
    key = add_key("phone")
    with store.changing() as conn:
        keys.KeyRemove("phone").apply(conn)
    assert listener.take_in({"at": 1}, keys.digest(key)) is False
    assert stored_reports() == []


def test_status_counts_refusals_by_key_and_for_no_key(listener, capsys):
    key = add_key("phone")
    add_key("tablet", "asleep", "--take")
    for _ in range(3):
        assert call(listener, {"at": 1})[0] == 401
    assert call(listener, b"{", key=key)[0] == 400
    assert call(listener, method="GET", key=key)[0] == 405
    listener.write_refusals()
    listener.write_refusals()
    assert cli.main(["status", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["door"] == {"port": 48763,
                            "refused": {"keys": {"phone": 2, "tablet": 0}, "no_key": 3}}
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Refused calls with the key phone: 2" in out
    assert "Refused calls with no valid key: 3" in out
    assert key not in out


def test_serving_ends_on_its_stop_and_writes_the_counts(capsys):
    server = door.Door(0, keys_fresh_s=0)
    stop = threading.Event()
    thread = threading.Thread(target=door.serve, args=(server, stop))
    thread.start()
    try:
        assert call(server, {"at": 1})[0] == 401
    finally:
        stop.set()
        thread.join(timeout=30)
    assert not thread.is_alive()
    with store.reading() as conn:
        assert keys.read_refusals(conn) == {keys.NO_KEY: 1}
    with pytest.raises(OSError):
        call(server, {"at": 1})


def test_the_daemon_refuses_to_run_while_the_door_is_off(capsys):
    assert settings.current()["door.enabled"] is False
    assert door.main() == 3
    out, err = capsys.readouterr()
    assert out == ""
    line, = err.splitlines()
    assert "door.enabled" in line


@pytest.mark.skipif(sys.platform == "win32", reason="Task Scheduler passes no socket")
@pytest.mark.parametrize("supervisor", ["systemd", "launchd"])
def test_the_daemon_serves_on_the_supervisors_socket(supervisor, monkeypatch):
    from moxi_tracker import listen

    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        port = held.getsockname()[1]
        passed = held.dup()
        if supervisor == "systemd":
            monkeypatch.setenv("LISTEN_PID", str(os.getpid()))
            monkeypatch.setenv("LISTEN_FDS", "1")
            monkeypatch.setenv("LISTEN_FDNAMES", "tracker-door")
            monkeypatch.setattr(listen, "_FIRST_FD", passed.detach())
        else:
            monkeypatch.delenv("LISTEN_PID", raising=False)
            monkeypatch.delenv("LISTEN_FDS", raising=False)
            monkeypatch.setattr(listen, "_launchd_fd", passed.detach)
            monkeypatch.setattr(listen, "_USES_LAUNCHD", True)
        monkeypatch.setattr(settings, "current", lambda: {
            "door.enabled": True, "door.port": port, "keep_days": 0})
        monkeypatch.setattr(door.signal, "signal", lambda *_: None)
        key = add_key("phone")

        def serve(server, stop):
            assert server.port == port
            assert not server.socket.get_inheritable()
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
            thread.start()
            try:
                assert call(server, {"at": 1, "asleep": True}, key=key)[:2] == (200, b"[]")
            finally:
                server.shutdown()
                thread.join()
                server.server_close()

        monkeypatch.setattr(door, "serve", serve)
        assert door.main() == 0
        assert held.getsockname() == ("127.0.0.1", port)
        if supervisor == "systemd":
            assert not ({"LISTEN_PID", "LISTEN_FDS", "LISTEN_FDNAMES"} & os.environ.keys())
    assert [item.report.at for item in stored_reports()] == [1]


def test_the_doctor_shows_the_door_and_each_keys_last_report(listener, monkeypatch):
    key = add_key("phone")
    add_key("tablet", "asleep", "--take")
    assert [row.detail for row in doctor.rows()[1:]] == ["off"]
    values = dict(settings.current().values)
    monkeypatch.setattr(settings, "current", lambda: {
        **values, "door.enabled": True, "door.port": listener.port})
    assert call(listener, {"at": 1}, key=key)[0] == 200
    rows = {row.name: row for row in doctor.rows()}
    assert rows["door"].state == "ok" and str(listener.port) in rows["door"].detail
    assert rows["door key phone"].detail.startswith("last report ")
    assert rows["door key tablet"].detail == "no report yet"
    listener.write_refusals()
    with store.reading() as conn:
        assert keys.read_refusals(conn) == {}

    free = door.Door(0)
    port = free.port
    free.server_close()
    monkeypatch.setattr(settings, "current", lambda: {
        **values, "door.enabled": True, "door.port": port})
    assert {row.name: row.state for row in doctor.rows()}["door"] == "fail"


def test_the_doctor_requires_an_answer_from_the_door(monkeypatch):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        monkeypatch.setattr(settings, "current", lambda: {
            "door.enabled": True, "door.port": held.getsockname()[1]})
        assert {row.name: row.state for row in doctor.rows()}["door"] == "fail"
