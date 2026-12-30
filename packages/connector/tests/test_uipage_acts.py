"""The connector's page acts in process: Revoke and Check again with every outcome and
code, the status route, a refusal by ui's place check that writes nothing, and the job id
rules."""

from __future__ import annotations

import pytest
import uipage_kit
from uipage_kit import post, seed_grants

from moxi_connector import calllog, grants, uipageacts, uipagehandlers
from moxi_connector.probe import Reply

JOB = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"
URL = "https://door.example.com"
#: ui's own place check, as the page asks it.
REAL_ELSEWHERE = uipagehandlers.elsewhere


@pytest.fixture
def jobs(monkeypatch):
    """A job runner of the test's own, closed at its end; ui's place check agrees."""
    lb = uipage_kit.loopback()
    runner = lb.jobs.Jobs(lb.busy, name="moxi.connector.page.test")
    monkeypatch.setattr(uipageacts, "JOBS", runner)
    monkeypatch.setattr(uipagehandlers, "elsewhere", lambda: None)
    yield runner
    runner.close()


def settle(runner) -> None:
    """Wait for every job submitted so far to end."""
    runner.close()


def status(job: str = JOB) -> dict:
    return uipage_kit.get("/api/status", job=job)


def raw_grants() -> bytes:
    return grants.grants_path().read_bytes()


# -- Revoke ------------------------------------------------------------------------------

def test_revoke_answers_202_with_the_status_link_and_revokes_by_the_page(config_file, jobs):
    config_file("")
    seed_grants()
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB}) == (
        202, {"status": f"/api/status?job={JOB}"})
    settle(jobs)
    got = status()
    assert (got["act"], got["phase"], got["outcome"], got["code"]) == (
        "revoke", "done", "revoked", None)
    kept = grants.Store().view()["grants"]
    assert kept["0a0b0c0d"]["revoked_by"] == "page" and kept["0a0b0c0d"]["revoked"]
    assert not kept["1a1b1c1d"].get("revoked")
    rows = [r for r in calllog.read_rows() if r.get("kind") == "revoke"]
    assert [(r.get("grant"), r.get("by")) for r in rows] == [("0a0b0c0d", "page")]


def test_revoke_of_one_revoked_already_leaves_the_file_as_it_is(config_file, jobs):
    config_file("")
    seed_grants()
    grants.Store().revoke("0a0b0c0d", by="cli")
    before = raw_grants()
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    settle(jobs)
    assert (status()["phase"], status()["outcome"]) == ("done", "already")
    assert raw_grants() == before
    assert grants.Store().view()["grants"]["0a0b0c0d"]["revoked_by"] == "cli"


def test_revoke_of_a_grant_not_kept_is_unknown_and_writes_nothing(config_file, jobs):
    config_file("")
    seed_grants()
    before = raw_grants()
    assert post("/api/revoke", {"grant": "99999999", "job": JOB})[0] == 202
    settle(jobs)
    assert (status()["phase"], status()["outcome"]) == ("done", "unknown")
    assert raw_grants() == before
    assert not [r for r in calllog.read_rows() if r.get("kind") == "revoke"]


def test_revoke_with_no_grants_file_is_unknown_and_makes_none(config_file, jobs):
    config_file("")
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    settle(jobs)
    assert (status()["phase"], status()["outcome"]) == ("done", "unknown")
    assert not grants.grants_path().exists()


def test_revoke_of_a_file_that_doesnt_parse_fails_unreadable(config_file, jobs):
    config_file("")
    path = grants.grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    settle(jobs)
    assert (status()["phase"], status()["code"]) == ("failed", "unreadable")
    assert path.read_text() == "{not json"


@pytest.mark.parametrize(("exc", "code"), [(PermissionError("denied"), "write"),
                                           (RuntimeError("boom"), "raised")])
def test_revoke_that_cant_write_fails_with_its_code_and_no_text(config_file, jobs,
                                                                monkeypatch, exc, code):
    from moxi import files

    config_file("")
    seed_grants()

    def update(*a, **kw):
        raise exc

    monkeypatch.setattr(files, "update", update)
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    settle(jobs)
    got = status()
    assert (got["phase"], got["code"]) == ("failed", code)
    assert str(exc) not in repr(got)


# -- the press and its job id ------------------------------------------------------------

@pytest.mark.parametrize("job", ["", "0123", "0123456789ABCDEF0123456789ABCDEF",
                                 "g123456789abcdef0123456789abcdef"])
def test_a_job_that_isnt_32_hex_characters_is_a_400(config_file, jobs, job):
    config_file("")
    seed_grants()
    before = raw_grants()
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": job})[0] == 400
    assert post("/api/check", {"job": job})[0] == 400
    assert raw_grants() == before


def test_the_same_press_sent_twice_runs_once(config_file, jobs):
    config_file("")
    seed_grants()
    body = {"grant": "0a0b0c0d", "job": JOB}
    assert post("/api/revoke", body)[0] == 202
    settle(jobs)
    stamp = grants.Store().view()["grants"]["0a0b0c0d"]["revoked"]
    assert post("/api/revoke", body)[0] == 202
    assert status()["outcome"] == "revoked"
    assert grants.Store().view()["grants"]["0a0b0c0d"]["revoked"] == stamp


def test_a_press_used_again_for_another_act_is_refused(config_file, jobs):
    config_file("")
    seed_grants()
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    assert post("/api/revoke", {"grant": "1a1b1c1d", "job": JOB}) == (
        422, {"refused": uipageacts.REUSED})
    settle(jobs)
    assert not grants.Store().view()["grants"]["1a1b1c1d"].get("revoked")


def test_the_status_of_a_job_this_server_doesnt_hold_is_unknown(config_file, jobs):
    config_file("")
    got = status(OTHER)
    assert (got["job"], got["act"], got["phase"], got["steps"]) == (OTHER, None, "unknown", [])
    assert uipage_kit.get_raw("/api/status", job="nope")[0] == 400


# -- the check before a write ------------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/revoke", "/api/check"])
def test_an_act_from_a_page_in_another_home_is_refused_and_writes_nothing(
        config_file, jobs, monkeypatch, path):
    config_file("enabled = true\n")
    seed_grants()
    before = raw_grants()
    line = "This page reads another Moxi home than your terminal."
    monkeypatch.setattr(uipagehandlers, "elsewhere", lambda: line)
    assert post(path, {"grant": "0a0b0c0d", "job": JOB} if "revoke" in path
                else {"job": JOB}) == (422, {"refused": line})
    settle(jobs)
    assert status()["phase"] == "unknown"
    assert raw_grants() == before
    assert list(calllog.read_rows()) == []


def test_ui_s_own_check_refuses_a_page_whose_env_differs(config_file, jobs,
                                                                 monkeypatch, tmp_path):
    import os

    from moxi import terminal

    monkeypatch.setattr(uipagehandlers, "elsewhere", REAL_ELSEWHERE)
    config_file("")
    seed_grants()
    before = raw_grants()
    there = dict(os.environ)
    # MOXI_HOME places Moxi's folders on every system; XDG_STATE_HOME moves nothing on
    # Windows, where the state folder is under the local application data folder.
    there["MOXI_HOME"] = str(tmp_path / "another-home")
    terminal.write(there)
    status_, body = post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})
    assert status_ == 422 and body["refused"], body
    assert raw_grants() == before
    terminal.write(dict(os.environ))
    assert post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})[0] == 202
    settle(jobs)
    assert grants.Store().view()["grants"]["0a0b0c0d"]["revoked_by"] == "page"


def test_ui_s_check_that_cant_load_takes_the_check_s_place(config_file, jobs, monkeypatch):
    from moxi import modules

    config_file("")
    seed_grants()
    before = raw_grants()
    monkeypatch.setattr(uipagehandlers, "elsewhere", REAL_ELSEWHERE)
    lb = uipage_kit.loopback()
    monkeypatch.setattr(uipage_kit, "loopback", lambda: lb)
    load = modules.load

    def broken(name, *, interface=None):
        if name == "ui" and interface == 5:
            return modules.Found(name=name, state=modules.BROKEN, reason="gone")
        return load(name, interface=interface)

    monkeypatch.setattr(modules, "load", broken)
    status_, body = post("/api/revoke", {"grant": "0a0b0c0d", "job": JOB})
    assert status_ == 422 and "couldn't load ui's place check" in body["refused"]
    assert raw_grants() == before


# -- Check again -------------------------------------------------------------------------

class Server:
    """The control socket, answered: `status` gives `answer`; `probe_expect` and
    `probe_seen` answer as a door that saw its nonce."""

    def __init__(self, answer=None, *, raises=None):
        self.answer = answer
        self.raises = raises
        self.asked: list[str] = []

    def __call__(self, method, params=None, *, wait=None):
        self.asked.append(method)
        if self.raises is not None:
            raise self.raises
        if method == "status":
            return self.answer
        if method == "probe_expect":
            return {"nonce": "n1"}
        if method == "probe_seen":
            return {"seen": True}
        raise AssertionError(method)


def door_fetch(unsigned: Reply | None):
    def fetch(method, url, headers, body):
        if method == "GET":
            return Reply(200, {}, b'{"resource": "' + URL.encode() + b'/mcp"}')
        if unsigned is None:
            raise OSError("no route")
        return unsigned
    return fetch


GOOD = Reply(401, {"www-authenticate": 'Bearer resource_metadata="x"'}, b"")


def test_check_again_with_the_switch_off_is_refused_off(config_file):
    from moxi import ipc

    config_file("")
    server = Server(raises=ipc.NotServing("nobody"))
    got = uipageacts.check_again(ask=server, fetch=door_fetch(GOOD))
    assert (got.state, got.value["refusal"]) == ("refused", "off")
    assert server.asked == [] and list(calllog.read_rows()) == []


@pytest.mark.parametrize(("server", "refusal"), [
    ("nobody", "no-answer"), ("timeout", "unknown"), ("no-url", "no-address"),
    ("not-a-dict", "unknown")])
def test_check_again_refusals(config_file, server, refusal):
    from moxi import ipc

    config_file("enabled = true\n")
    ask = {"nobody": Server(raises=ipc.NotServing("nobody")),
           "timeout": Server(raises=ipc.IpcError("late")),
           "no-url": Server({"pid": 1, "url": None}),
           "not-a-dict": Server(["status"])}[server]
    got = uipageacts.check_again(ask=ask, fetch=door_fetch(GOOD))
    assert (got.state, got.value["refusal"]) == ("refused", refusal)
    assert list(calllog.read_rows()) == []


def test_check_again_passes_and_writes_its_row(config_file):
    config_file("enabled = true\n")
    got = uipageacts.check_again(ask=Server({"pid": 1, "url": URL}), fetch=door_fetch(GOOD))
    assert got.state == "done"
    v = got.value
    assert (v["outcome"], v["passed"], v["failed"], v["unsigned_status"]) == (
        "passed", True, None, 401)
    assert [s["step"] for s in v["steps"]] == ["register", "reach", "unsigned"]
    assert {s["state"] for s in v["steps"]} == {"passed"}
    row = calllog.last({"check"})
    assert row["passed"] is True and row["url"] == URL


@pytest.mark.parametrize(("unsigned", "status_"), [(Reply(200, {}, b"{}"), 200),
                                                   (Reply(500, {}, b""), 500), (None, None)])
def test_check_again_that_fails_names_the_step_and_what_the_unsigned_call_got(
        config_file, unsigned, status_):
    config_file("enabled = true\n")
    got = uipageacts.check_again(ask=Server({"pid": 1, "url": URL}),
                                 fetch=door_fetch(unsigned))
    v = got.value
    assert (got.state, v["outcome"], v["passed"], v["failed"], v["unsigned_status"]) == (
        "done", "failed", False, "unsigned", status_)
    assert calllog.last({"check"})["unsigned_status"] == status_


def test_check_again_over_the_route_ends_in_its_status(config_file, jobs, monkeypatch):
    from moxi import ipc

    from moxi_connector import checks

    config_file("enabled = true\n")

    def ask(method, params=None, *, wait=None):
        raise ipc.NotServing("nobody")

    monkeypatch.setattr(checks, "ask", ask)
    assert post("/api/check", {"job": JOB}) == (202, {"status": f"/api/status?job={JOB}"})
    settle(jobs)
    got = status()
    assert (got["act"], got["phase"], got["refusal"]) == ("check", "refused", "no-answer")
