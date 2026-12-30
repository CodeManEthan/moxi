"""The page's Shut off in a test home: its three steps, each reported, the switch step's
every code and what it reads after it, a switch step held behind the core lock, and a
sign-in made between the steps."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
import uipage_kit
from kit import wait_for
from uipage_kit import post, seed_grants

from moxi import ipc
from moxi_connector import checks, grants, settings, shut, uipageacts, uipagehandlers

JOB = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def jobs(monkeypatch):
    """A job runner of the test's own; ui's place check agrees; the switch step asks for
    a short while; nobody listens on the control socket."""
    lb = uipage_kit.loopback()
    runner = lb.jobs.Jobs(lb.busy, name="moxi.connector.page.test")
    monkeypatch.setattr(uipageacts, "JOBS", runner)
    monkeypatch.setattr(uipagehandlers, "elsewhere", lambda: None)
    monkeypatch.setattr(uipageacts, "SWITCH_WAIT", 0.3)
    monkeypatch.setattr(uipageacts, "SWITCH_POLL", 0.01)
    monkeypatch.setattr(checks, "ask", nobody)
    yield runner
    runner.close()


def nobody(method, params=None, *, wait=None):
    raise ipc.NotServing("nobody")


@pytest.fixture
def applied(monkeypatch):
    import moxi.config

    got = []
    monkeypatch.setattr(moxi.config, "apply_units",
                        lambda module, key, **kw: got.append((module, key)) or [])
    return got


def shut_off(runner) -> dict:
    assert post("/api/shut-off", {"job": JOB}) == (202, {"status": f"/api/status?job={JOB}"})
    runner.close()
    return uipage_kit.get("/api/status", job=JOB)


def steps(got: dict) -> list[tuple]:
    return [(s["step"], s["state"], s["code"]) for s in got["steps"]]


def test_a_posted_shut_off_revokes_every_grant_turns_the_switch_off_and_reads_it_stopped(
        config_file, jobs, applied):
    config_file("enabled = true\n")
    seed_grants()
    got = shut_off(jobs)
    assert (got["act"], got["phase"]) == ("shut-off", "done")
    assert steps(got) == [("revoke", "done", None), ("switch", "done", None),
                          ("address", "skipped", None)]
    assert {g["revoked_by"] for g in grants.Store().view()["grants"].values()} == {"page"}
    assert not settings.enabled() and applied == [("connector", "enabled")]
    live = uipage_kit.get("/api/signins")["live"]
    assert live == []


def test_each_step_is_reported_as_it_starts_and_ends(config_file, jobs, applied, monkeypatch):
    config_file("enabled = true\n")
    seen = []
    real = uipageacts.SHUT_STEPS

    def watching(name, run):
        def step():
            seen.append(steps(uipageacts.status_of(JOB)))
            return run()
        return name, step

    monkeypatch.setattr(uipageacts, "SHUT_STEPS", tuple(watching(n, r) for n, r in real))
    shut_off(jobs)
    assert seen == [
        [("revoke", "running", None)],
        [("revoke", "done", None), ("switch", "running", None)],
        [("revoke", "done", None), ("switch", "done", None), ("address", "running", None)]]


@pytest.mark.parametrize(("failure", "code"), [("parse", "unreadable"), ("write", "write"),
                                               ("raise", "raised")])
def test_a_revoke_that_fails_is_coded_and_the_next_steps_still_run(
        config_file, jobs, applied, monkeypatch, failure, code):
    config_file("enabled = true\n")
    if failure == "parse":
        path = grants.grants_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json")
    else:
        seed_grants()
        exc = PermissionError("denied") if failure == "write" else RuntimeError("boom")

        def revoke(*, by):
            raise exc

        monkeypatch.setattr(shut, "revoke_every_grant", revoke)
    got = shut_off(jobs)
    assert got["phase"] == "failed"
    assert steps(got) == [("revoke", "failed", code), ("switch", "done", None),
                          ("address", "skipped", None)]
    assert not settings.enabled()


def _config_error(code):
    from moxi.config import ConfigError

    exc = ConfigError("connector.toml", "enabled", "held", "try again")
    exc.exit_code = code
    return exc


@pytest.mark.parametrize(("raised", "code"), [
    (_config_error(75), "locked"), (_config_error(2), "config"),
    (RuntimeError("boom"), "raised")])
def test_a_switch_that_cant_be_set_is_coded(config_file, jobs, monkeypatch, raised, code):
    config_file("enabled = true\n")
    seed_grants()

    def switch_off(*, by):
        raise raised

    monkeypatch.setattr(shut, "switch_off", switch_off)
    got = shut_off(jobs)
    assert steps(got) == [("revoke", "done", None), ("switch", "failed", code),
                          ("address", "skipped", None)]
    assert "boom" not in repr(got) and "held" not in repr(got)


def test_a_switch_written_whose_unit_didnt_follow_is_units(config_file, jobs, monkeypatch):
    config_file("enabled = true\n")
    monkeypatch.setattr(shut, "switch_off", lambda *, by: [SimpleNamespace(ok=True),
                                                           SimpleNamespace(ok=False)])
    got = shut_off(jobs)
    assert steps(got)[1] == ("switch", "failed", "units")


@pytest.mark.parametrize(("answer", "code"), [("answers", "still-on"), ("late", "unknown")])
def test_a_server_that_still_answers_or_doesnt_say_after_the_switch(
        config_file, jobs, applied, monkeypatch, answer, code):
    config_file("enabled = true\n")
    asked = []

    def ask(method, params=None, *, wait=None):
        asked.append(time.monotonic())
        if answer == "late":
            raise ipc.IpcError("no answer in time")
        return {"pid": 4321, "url": "https://door.example.com"}

    monkeypatch.setattr(checks, "ask", ask)
    started = time.monotonic()
    got = shut_off(jobs)
    assert steps(got)[1] == ("switch", "failed", code)
    assert not settings.enabled()
    assert len(asked) > 1 and asked[-1] - started >= uipageacts.SWITCH_WAIT


#: A process of its own that holds the core lock until its stdin closes, as an install
#: in another terminal does.
HOLDER = """
import sys
from moxi import files, paths
with files.lock(paths.core_lock()):
    print("held", flush=True)
    sys.stdin.read()
"""


def test_the_switch_step_held_behind_the_core_lock_answers_202_and_reads_running(
        config_file, jobs):
    import subprocess
    import sys

    config_file("enabled = true\n")
    seed_grants()
    holder = subprocess.Popen([sys.executable, "-c", HOLDER], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"held"
        assert post("/api/shut-off", {"job": JOB})[0] == 202
        got = wait_for(lambda: (lambda s: s if len(s["steps"]) == 2 else None)(
            uipage_kit.get("/api/status", job=JOB)))
        assert got["phase"] == "running"
        assert steps(got) == [("revoke", "done", None), ("switch", "running", None)]
        # The core lock is still held: the step goes on waiting, and says so.
        time.sleep(0.5)
        assert steps(uipage_kit.get("/api/status", job=JOB))[1] == ("switch", "running", None)
        assert settings.enabled() is False
    finally:
        holder.stdin.close()
        holder.wait(10)
        holder.stdout.close()
    jobs.close(30)
    got = uipage_kit.get("/api/status", job=JOB)
    assert got["phase"] in ("done", "failed") and steps(got)[1][1] != "running"
    assert not settings.enabled()


def test_a_sign_in_made_between_the_steps_stays_live_and_revoke_ends_it(
        config_file, jobs, applied, monkeypatch):
    config_file("enabled = true\n")
    seed_grants()
    real = shut.switch_off
    made = {}

    def switch_off(*, by):
        store = grants.Store()
        client = next(iter(store.view()["clients"]))
        made["id"] = store.add_grant(client, label="late",
                                     resource="https://door.example.com/mcp",
                                     access_hash="1" * 64, refresh_hash="2" * 64, app="claude")
        return real(by=by)

    monkeypatch.setattr(shut, "switch_off", switch_off)
    got = shut_off(jobs)
    assert got["phase"] == "done"
    live = uipage_kit.get("/api/signins")["live"]
    assert [row["id"] for row in live] == [made["id"]]
    lb = uipage_kit.loopback()
    monkeypatch.setattr(uipageacts, "JOBS", again := lb.jobs.Jobs(lb.busy, name="again"))
    assert post("/api/revoke", {"grant": made["id"], "job": "f" * 32})[0] == 202
    again.close()
    assert uipage_kit.get("/api/signins")["live"] == []


def test_shut_off_is_single(config_file, jobs, monkeypatch):
    config_file("enabled = true\n")
    gate = threading.Event()

    def revoke_step():
        gate.wait(10)
        return uipageacts._step("revoke", "done")

    monkeypatch.setattr(uipageacts, "SHUT_STEPS", (("revoke", revoke_step),))
    assert post("/api/shut-off", {"job": JOB})[0] == 202
    other = "f" * 32
    assert post("/api/shut-off", {"job": other})[0] == 202
    gate.set()
    jobs.close()
    assert uipage_kit.get("/api/status", job=other)["phase"] == "unknown"
    assert uipage_kit.get("/api/status", job=JOB)["phase"] == "done"
