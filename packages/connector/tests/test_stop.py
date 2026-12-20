"""The helper Task Scheduler uses to ask the connector to stop cleanly."""

from __future__ import annotations

from moxi import ipc

from moxi_connector import stop


def test_request_waits_until_cleanup_closes_the_control_socket():
    calls = []

    def ask(method, params=None, *, wait=None):
        calls.append((method, wait))
        if method == "stop":
            return {"stopping": True}
        if len(calls) == 2:
            return {"still": "serving"}
        raise ipc.IpcError("closed")

    now = [0.0]

    def sleep(seconds):
        now[0] += seconds

    assert stop.request(ask=ask, clock=lambda: now[0], sleep=sleep) is None
    assert calls[0] == ("stop", None)
    assert [method for method, _ in calls[1:]] == ["status", "status"]


def test_request_reports_an_invalid_stop_answer():
    assert stop.request(ask=lambda *args, **kwargs: {"stopping": False}) == (
        "the connector's stop request returned an invalid answer")


def test_request_reports_a_daemon_that_never_closes():
    now = [0.0]

    def ask(method, params=None, *, wait=None):
        return {"stopping": True} if method == "stop" else {}

    def sleep(seconds):
        now[0] += seconds

    problem = stop.request(ask=ask, clock=lambda: now[0], sleep=sleep)

    assert problem == f"the connector still answered after {stop.REQUEST_STOP_WAIT_S:g} s"


def test_main_refuses_arguments_and_reports_a_failed_request(capsys, monkeypatch):
    assert stop.main(["extra"]) == 2
    assert "takes no arguments" in capsys.readouterr().err
    monkeypatch.setattr(stop, "request", lambda: "not serving")
    assert stop.main([]) == 1
    assert "not serving" in capsys.readouterr().err
