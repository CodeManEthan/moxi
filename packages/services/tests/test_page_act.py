"""services' page server: `/api/act`, the desk's one plain act, and what every act route
refuses beyond the verb: an enable or disable of a Moxi row.

No test reaches a supervisor: the `fake` fixture puts a fake `moxi.units` in place, and
the `site` fixture shows the tests no other installed module's daemons and timers.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

import pytest

from moxi_services import acts, approvals, jobs, page, pagehandlers, store

from fake_units import Unit
from page_kit import LB, send, served
from removal_kit import listener

JOB = "0123456789abcdef0123456789ABCDEF"
OTHER_JOB = "f" * 32
KEY = "K" * 43
PY = sys.executable


@pytest.fixture(autouse=True)
def fresh_page(monkeypatch, site, fake):
    # The operator's own page: its requests carry ui's person mark.
    monkeypatch.setattr(pagehandlers, "page_person", lambda: True)
    table = jobs.Jobs(LB.busy)
    monkeypatch.setattr(pagehandlers, "JOBS", table)
    monkeypatch.setattr(pagehandlers, "_known", {})
    monkeypatch.setattr(pagehandlers, "_streaks", {})
    monkeypatch.setattr(pagehandlers, "_logged", set())
    yield fake
    table.close()


def get(path: str, query: str = "") -> tuple[int, dict | None]:
    return asyncio.run(send(served(), "GET", path, query=query))


def post(path: str, body: dict, *, key: str | None = None) -> tuple[int, dict | None]:
    return asyncio.run(send(served(), "POST", path, body=body, key=key))


def act(name: str, ident: str, job: str = JOB, **extra) -> tuple[int, dict | None]:
    return post("/api/act", {"act": name, "id": ident, "job": job, **extra})


def accepted(answer: tuple[int, dict | None]) -> str:
    status, body = answer
    assert status == 202, answer
    path, _, job = body["status"].partition("?job=")
    assert path == page.STATUS_ROUTE and job, body
    return job


def refused(answer: tuple[int, dict | None]) -> str:
    status, body = answer
    assert status == 422, answer
    return body["refused"]


def ended(job: str, within: float = 10.0) -> dict:
    deadline = time.monotonic() + within
    while True:
        status, found = get(page.STATUS_ROUTE, f"job={job}")
        assert status == 200, found
        if found["state"] != "running":
            return found
        assert time.monotonic() < deadline, found
        time.sleep(0.01)


def a_daemon(name: str = "web", **extra) -> None:
    assert acts.add_written(name, [PY, "-m", "http.server"], caller=approvals.PERSON, **extra).ok


def a_timer(name: str = "nightly", **extra) -> None:
    assert acts.add_written(name, [PY], is_timer=True, every="1h", caller=approvals.PERSON,
                            **extra).ok


@pytest.fixture
def notes(site, fake):
    """A Moxi module, notes, with a daemon, running."""
    site.module("notes", 'SUMMARY = "notes"\n'
                         'DAEMONS = {"sync": {"command": "moxi-notes-sync"}}\n')
    fake.modules[("notes", "sync")] = Unit("daemon", enabled=True, active=True)
    return "notes/sync"


@pytest.fixture
def relay(site, fake, monkeypatch):
    """A Moxi module, jotter, with a daemon behind a switch of its own, off: a Moxi row
    an approval covers."""
    from moxi_services import state

    site.module("jotter", 'SUMMARY = "jotter"\n'
                          'DAEMONS = {"relay": {"command": "moxi-jotter-relay", '
                          '"switch": "relay.enabled"}}\n')
    fake.modules[("jotter", "relay")] = Unit("daemon", enabled=False)
    monkeypatch.setattr(state, "switch_on", lambda module, switch: switch is None)
    return "jotter/relay"


# -- each act -------------------------------------------------------------------------------

@pytest.mark.parametrize("name, on, active", [("start", False, True),
                                              ("stop", True, False),
                                              ("restart", True, True)])
def test_a_daemons_start_stop_and_restart(fake, name, on, active):
    a_daemon(enable=on)
    found = ended(accepted(act(name, "web")))
    assert (found["job"], found["act"], found["id"], found["state"]) == (
        JOB, name, "services/web", "done"), found
    assert (name, "services", ("web",), False) in fake.calls
    assert fake.written["web"].active is active
    if name == "stop":
        assert store.get("web").changed_by == pagehandlers.BY


@pytest.mark.parametrize("extra, verb", [({}, "start"), ({"restart": False}, "start"),
                                         ({"restart": True}, "restart")])
def test_a_timers_run_now_and_run_again(fake, extra, verb):
    a_timer(enable=True)
    found = ended(accepted(act("run", "nightly", **extra)))
    assert (found["act"], found["state"]) == ("run", "done"), found
    assert (verb, "services", ("nightly",), False) in fake.calls


def test_a_timers_stop_ends_its_run(fake):
    a_timer(enable=True)
    assert ended(accepted(act("stop", "nightly")))["state"] == "done"
    assert ("stop", "services", ("nightly",), False) in fake.calls


@pytest.mark.parametrize("name, on", [("enable", True), ("disable", False)])
def test_enable_and_disable_of_a_row_of_his(fake, name, on):
    a_daemon(enable=not on)
    found = ended(accepted(act(name, "web")))
    assert (found["act"], found["state"]) == (name, "done"), found
    assert store.get("web").enabled is on and fake.written["web"].enabled is on


def test_remove_of_a_row_of_his():
    a_daemon()
    found = ended(accepted(act("remove", "web")))
    assert (found["act"], found["state"]) == ("remove", "done"), found
    assert store.get("web") is None


def test_an_act_the_verb_refuses_ends_refused(fake):
    a_daemon()
    fake.supervisor = None
    found = ended(accepted(act("start", "web")))
    assert (found["state"], found["code"]) == ("refused", 3)


def test_an_act_on_no_row_is_refused_before_any_job():
    assert "no service is named gone" in refused(act("stop", "gone"))
    assert pagehandlers.JOBS.get(JOB) is None


# -- the job id -----------------------------------------------------------------------------------

def test_a_repeated_job_gets_the_same_link_and_acts_nothing(fake):
    a_daemon(enable=True)
    job = accepted(act("stop", "web"))
    ended(job)
    assert accepted(act("stop", "services/web")) == job == JOB
    assert len([c for c in fake.calls if c[0] == "stop"]) == 1


def test_a_job_reused_for_another_act_or_row_is_refused(fake):
    a_daemon(enable=True)
    a_daemon("api", enable=True)
    ended(accepted(act("stop", "web")))
    assert refused(act("start", "web")) == pagehandlers.KEY_REUSED
    assert refused(act("stop", "api")) == pagehandlers.KEY_REUSED
    assert len([c for c in fake.calls if c[0] == "stop"]) == 1


@pytest.mark.parametrize("job", ["0123", "g" * 32, "0" * 31 + "-"])
def test_a_job_that_isnt_32_hex_characters_is_refused(job):
    a_daemon()
    assert refused(act("start", "web", job=job)) == pagehandlers.JOB_SHAPE


def test_a_job_longer_than_32_is_refused_by_its_shape():
    a_daemon()
    status, _ = act("start", "web", job="0" * 33)
    assert status == 400 and pagehandlers.JOBS.get("0" * 33) is None


# -- what an act takes -----------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["start", "restart"])
def test_a_timers_start_and_restart_go_through_run(name):
    a_timer(enable=True)
    assert refused(act(name, "nightly")) == pagehandlers.TIMER_RUNS
    assert pagehandlers.JOBS.get(JOB) is None


def test_run_refuses_a_daemon():
    a_daemon()
    assert refused(act("run", "web")) == pagehandlers.DAEMON_STARTS


@pytest.mark.parametrize("name", ["start", "stop", "restart", "enable", "disable",
                                  "remove"])
def test_restart_goes_with_run_only(name):
    a_daemon()
    assert refused(act(name, "web", restart=True)) == pagehandlers.RESTART_RUN_ONLY


@pytest.mark.parametrize("name", ["start", "run", "enable", "disable", "remove"])
@pytest.mark.parametrize("field", [{"ends": 0}, {"ends_unread": True}])
def test_ends_goes_with_stop_and_restart_only(name, field):
    a_daemon()
    assert refused(act(name, "web", **field)) == pagehandlers.ENDS_STOP_ONLY


def test_an_act_it_doesnt_know_is_refused_by_its_shape():
    a_daemon()
    status, _ = act("wipe", "web")
    assert status == 400 and pagehandlers.JOBS.get(JOB) is None


# -- a Moxi row's on and off -----------------------------------------------------------------------

@pytest.mark.parametrize("name", ["enable", "disable"])
@pytest.mark.parametrize("route", ["/api/act", "confirmed"])
def test_enable_and_disable_of_a_moxi_row_are_refused_on_every_route(fake, notes, name,
                                                                     route):
    if route == "/api/act":
        answer = act(name, notes)
    else:
        answer = post(f"/api/{name}", {"id": notes}, key=KEY)
    assert refused(answer) == "Its on and off is in Settings › notes."
    assert pagehandlers.JOBS.get(JOB) is None and pagehandlers.JOBS.get(KEY) is None
    assert not [c for c in fake.calls if c[0] in ("enable", "disable", "plan", "apply")]


def test_a_moxi_rows_stop_and_start_still_go(fake, notes):
    assert ended(accepted(act("stop", notes)))["state"] == "done"
    assert ended(accepted(act("start", notes, job=OTHER_JOB)))["state"] == "done"


# -- the person mark, and Approve and Decline -------------------------------------------------

def unmarked(monkeypatch) -> None:
    """The page's requests carry no person mark: opened from an agent's session."""
    monkeypatch.setattr(pagehandlers, "page_person", lambda: False)


def a_waiting_timer(name: str = "nightly") -> store.Request:
    """A timer, off, with an agent's request waiting."""
    a_timer(name)
    assert acts.enable(name, caller=approvals.other(name="an agent")).code == 3
    return store.read_ledger().waiting(f"services/{name}")


def standing(ident: str = "services/nightly"):
    return store.read_ledger().standing(ident)


def test_a_marked_enable_turns_on_and_records_the_page_approval(fake):
    a_timer()
    assert ended(accepted(act("enable", "nightly")))["state"] == "done"
    assert fake.written["nightly"].enabled is True
    found = standing()
    assert (found.way, found.given_by) == (approvals.WAY_PAGE, approvals.BY_PAGE_PERSON)
    assert found.used_by == approvals.BY_PAGE_PERSON


def test_an_unmarked_enable_is_the_request_path_and_the_row_reads_waiting(fake,
                                                                          monkeypatch):
    a_timer()
    unmarked(monkeypatch)
    found = ended(accepted(post("/api/enable", {"id": "nightly"}, key=KEY)))
    assert found["state"] == "refused" and found["code"] == 3
    assert any("approve" in line for line in found["lines"]), found
    assert fake.written["nightly"].enabled is False and standing() is None
    request = store.read_ledger().waiting("services/nightly")
    assert request.asked_by == pagehandlers.BY_UNMARKED
    [row] = [r for r in get("/api/rows")[1]["rows"] if r["id"] == "services/nightly"]
    assert row["approval"] == {"state": approvals.WAITING, "reason": None,
                               "request": request.id, "digest": request.digest}


def test_an_unmarked_add_with_enable_adds_it_off_and_asks(fake, monkeypatch):
    unmarked(monkeypatch)
    found = ended(accepted(post("/api/add", {"name": "nightly", "kind": "timer",
                                             "command": PY, "every": "1h",
                                             "enable": True})))
    assert found["state"] == "refused", found
    assert fake.written["nightly"].enabled is False
    assert store.read_ledger().waiting("services/nightly") is not None


def test_a_marked_add_with_enable_records_the_page_approval(fake):
    found = ended(accepted(post("/api/add", {"name": "nightly", "kind": "timer",
                                             "command": PY, "every": "1h",
                                             "enable": True})))
    assert found["state"] == "done", found
    assert standing().way == approvals.WAY_PAGE


def test_an_unmarked_disable_pauses_and_a_marked_one_ends(fake, monkeypatch):
    a_timer(enable=True)
    unmarked(monkeypatch)
    assert ended(accepted(act("disable", "nightly")))["state"] == "done"
    assert standing().paused is not None
    monkeypatch.setattr(pagehandlers, "page_person", lambda: True)
    assert ended(accepted(act("enable", "nightly", OTHER_JOB)))["state"] == "done"
    assert ended(accepted(act("disable", "nightly", "e" * 32)))["state"] == "done"
    assert standing() is None
    assert (store.read_ledger().last_ended("services/nightly").end_reason
            == approvals.ENDED_OFF_PAGE)


@pytest.mark.parametrize("marked", [True, False])
def test_a_remove_of_an_approved_row_tells_the_operator_only_without_the_mark(
        fake, monkeypatch, marked):
    a_timer(enable=True)
    if not marked:
        unmarked(monkeypatch)
    assert ended(accepted(act("remove", "nightly")))["state"] == "done"
    told = [m for m in store.read_messages() if "services/nightly" in m.rows]
    assert bool(told) is not marked


def test_a_remove_from_the_page_calls_the_listeners(fake, site, monkeypatch):
    a_timer()
    lis = listener(site, monkeypatch)
    lis.plan(call="refuse", reason="its record can't be closed",
             fix="moxi widgets forget services/nightly")
    found = ended(accepted(act("remove", "nightly")))
    assert found["state"] == "refused" and found["code"] == 3, found
    assert store.get("nightly") is not None and not store.get("nightly").removing
    lis.plan()
    again = ended(accepted(act("remove", "nightly", job=OTHER_JOB)))
    assert again["state"] == "done", again
    assert lis.ids == ["services/nightly", "services/nightly"]
    assert store.get("nightly") is None


def test_approve_ends_the_request_shown_and_turns_nothing_on(fake):
    request = a_waiting_timer()
    found = ended(accepted(act("approve", "nightly", request=request.id,
                               digest=request.digest)))
    assert found["state"] == "done", found
    assert fake.written["nightly"].enabled is False
    ledger = store.read_ledger()
    assert ledger.waiting("services/nightly") is None
    assert ledger.request(request.id).end_reason == approvals.ENDED_APPROVED
    assert standing().way == approvals.WAY_PAGE and standing().digest == request.digest


def test_decline_through_the_confirmed_route_ends_the_request(fake):
    request = a_waiting_timer()
    found = ended(accepted(post("/api/decline", {"id": "nightly", "request": request.id,
                                                 "digest": request.digest}, key=KEY)))
    assert found["state"] == "done", found
    ledger = store.read_ledger()
    assert ledger.waiting("services/nightly") is None
    assert ledger.decline("services/nightly").declined_by == approvals.BY_PAGE_PERSON
    assert standing() is None


@pytest.mark.parametrize("what", ["replaced", "digest"])
def test_a_press_on_a_replaced_request_or_a_moved_digest_approves_nothing(fake, what):
    request = a_waiting_timer()
    shown = ("r-gone", request.digest) if what == "replaced" else (request.id, "0" * 64)
    found = ended(accepted(act("approve", "nightly", request=shown[0], digest=shown[1])))
    assert found["state"] == "refused" and "Nothing is approved" in found["lines"][0]
    ledger = store.read_ledger()
    assert ledger.waiting("services/nightly") == request and standing() is None


def test_with_no_request_waiting_the_digest_alone_approves(fake):
    a_timer()
    shown = get("/api/row", "id=nightly")[1]["approve"]
    assert shown["request"] is None and shown["block"] and shown["why"] is None
    found = ended(accepted(act("approve", "nightly", digest=shown["digest"])))
    assert found["state"] == "done", found
    assert standing().digest == shown["digest"]
    assert get("/api/row", "id=nightly")[1]["approve"]["why"] == pagehandlers.NO_BLOCK_APPROVED


def test_a_press_on_the_open_request_after_the_row_changed_approves_nothing_and_asks_again(
        fake):
    request = a_waiting_timer()
    # The row changes while its request stays open: the press shows the request as it was.
    store.write(lambda conn: store._set(conn, "nightly", "test", "argv",
                                        json.dumps([PY, "-V"])))
    found = ended(accepted(act("approve", "nightly", request=request.id,
                               digest=request.digest)))
    assert found["state"] == "refused" and found["code"] == 3, found
    assert "changed while the question stood" in found["lines"][0], found
    ledger = store.read_ledger()
    assert standing() is None
    again = ledger.waiting("services/nightly")
    assert again is not None and again.id != request.id and again.digest != request.digest
    assert ledger.request(request.id).end_reason is not None
    assert again.block.split("\n") == get("/api/row", "id=nightly")[1]["approve"]["block"]


def a_wide_timer(name: str, wide: int) -> dict:
    """A timer whose command line carries `wide` characters past ASCII; its row's read."""
    assert acts.add_written(name, [PY, "\u00e9" * wide], is_timer=True, every="1h",
                            caller=approvals.PERSON).ok
    status, found = get("/api/row", f"id={name}")
    assert status == 200, found
    return found["approve"]


def sent(block: list[str]) -> int:
    """A block's length as the page server sends it: its JSON, escapes included."""
    return len(json.dumps(block, separators=(",", ":")))


def test_a_block_is_measured_as_it_is_sent_so_a_wide_one_is_long():
    # 180,000 characters, fewer than 200,000, but over a megabyte as JSON escapes them.
    shown = a_wide_timer("wide", 180_000)
    assert shown == {"block": None, "code": None, "request": None, "digest": None,
                     "why": pagehandlers.NO_BLOCK_LONG}


def test_a_block_just_under_the_cap_is_shown_whole_and_one_over_is_long():
    probe = a_wide_timer("wide0", 1000)["block"]
    # Each added character past ASCII adds six to the JSON; names of one length.
    wide = 1000 + (pagehandlers.BLOCK_MAX - sent(probe)) // 6
    under = a_wide_timer("wide1", wide)
    assert pagehandlers.BLOCK_MAX - 6 < sent(under["block"]) <= pagehandlers.BLOCK_MAX
    assert under["why"] is None and under["digest"]
    assert a_wide_timer("wide2", wide + 1)["why"] == pagehandlers.NO_BLOCK_LONG


@pytest.mark.parametrize("name, end", [("approve", approvals.ENDED_APPROVED),
                                       ("decline", approvals.ENDED_DECLINED)])
def test_a_moxi_rows_approve_and_decline_go_with_the_mark(fake, relay, name, end):
    assert acts.enable(relay, caller=approvals.other(name="an agent")).code == 3
    request = store.read_ledger().waiting(relay)
    assert request is not None
    shown = get("/api/row", f"id={relay}")[1]["approve"]
    assert (shown["request"], shown["digest"]) == (request.id, request.digest), shown
    found = ended(accepted(act(name, relay, request=request.id, digest=request.digest)))
    assert found["state"] == "done", found
    ledger = store.read_ledger()
    assert ledger.waiting(relay) is None and ledger.request(request.id).end_reason == end
    if name == "approve":
        assert standing(relay).way == approvals.WAY_PAGE
        assert standing(relay).digest == request.digest
    else:
        assert standing(relay) is None
        assert ledger.decline(relay).declined_by == approvals.BY_PAGE_PERSON
    # Nothing is turned on: the row's unit stays off and no call names it.
    assert fake.modules[("jotter", "relay")].enabled is False
    assert not [c for c in fake.calls if c[0] in ("enable", "start") or "relay" in str(c[1:])
                and c[0] not in ("status", "written")]


#: A module whose one timer has no switch, declared at run time as such a timer is.
SCRIBE = '''
SUMMARY = "scribe"
UNITS_FROM = "moxi_scribe.declared:units"
'''
SCRIBE_UNITS = '''
def units():
    return {"timers": {"tick": {"command": "moxi-scribe-tick", "every": "5m"}}}
'''


def test_the_ask_to_write_a_timer_with_no_switch_is_approved_on_the_page(fake, site):
    site.module("scribe", SCRIBE)
    site.write("moxi_scribe/declared.py", SCRIBE_UNITS)
    tick = "scribe/tick"
    # With nothing asked the row has nothing to approve, as before.
    assert get("/api/row", f"id={tick}")[1]["approve"] is None
    assert acts.enable(tick, caller=approvals.other(name="an agent")).code == 3
    request = store.read_ledger().waiting(tick)
    found = get("/api/row", f"id={tick}")[1]
    assert found["row"]["approval"]["state"] == approvals.WAITING
    shown = found["approve"]
    assert (shown["request"], shown["digest"]) == (request.id, request.digest), shown
    assert approvals.WRITE_LINE in shown["block"]
    done = ended(accepted(act("approve", tick, request=request.id, digest=request.digest)))
    assert done["state"] == "done", done
    approval = standing(tick)
    assert approval.way == approvals.WAY_PAGE and approval.digest == request.digest
    assert approval.given_by == approvals.BY_PAGE_PERSON
    # The press writes nothing: the asking run's own enable does, on the approval.
    assert ("scribe", "tick") not in fake.modules
    assert acts.enable(tick, caller=approvals.other(name="an agent")).ok
    assert ("scribe", "tick") in fake.modules


def test_a_moxi_rows_approve_is_refused_without_the_mark(fake, relay, monkeypatch):
    assert acts.enable(relay, caller=approvals.other(name="an agent")).code == 3
    request = store.read_ledger().waiting(relay)
    unmarked(monkeypatch)
    assert refused(act("approve", relay, request=request.id,
                       digest=request.digest)) == pagehandlers.NO_MARK
    assert store.read_ledger().waiting(relay) == request and standing(relay) is None


@pytest.mark.parametrize("route", ["/api/act", "/api/approve", "/api/decline"])
def test_approve_and_decline_are_refused_without_the_mark(fake, monkeypatch, route):
    request = a_waiting_timer()
    unmarked(monkeypatch)
    shown = {"id": "nightly", "request": request.id, "digest": request.digest}
    if route == "/api/act":
        answer = act("approve", "nightly", request=request.id, digest=request.digest)
    else:
        answer = post(route, shown, key=KEY)
    assert refused(answer) == pagehandlers.NO_MARK
    assert store.read_ledger().waiting("services/nightly") == request


def test_the_shown_fields_go_with_approve_and_decline_only(fake):
    a_timer()
    assert refused(act("enable", "nightly", digest="d")) == pagehandlers.SHOWN_APPROVAL_ONLY
    assert refused(act("approve", "nightly")) == pagehandlers.DIGEST_NEEDED


def test_the_block_is_in_the_rows_read_only_with_the_mark(fake, monkeypatch):
    request = a_waiting_timer()
    shown = get("/api/row", "id=nightly")[1]["approve"]
    assert shown == {"block": request.block.split("\n"), "code": request.code,
                     "request": request.id, "digest": request.digest, "why": None}
    listed = json.dumps(get("/api/rows")[1])
    assert request.code not in listed and request.block.split("\n")[0] not in listed
    unmarked(monkeypatch)
    assert get("/api/row", "id=nightly")[1]["approve"] == {
        "block": None, "code": None, "request": None, "digest": None,
        "why": pagehandlers.NO_BLOCK_MARK}


def test_the_block_goes_out_unmarked_and_the_command_line_stays_redacted():
    approve_out = page.ONE["approve"]
    assert approve_out.items["block"].mark is None
    assert approve_out.items["block"].items.mark is None
    assert page.ROW.items["argv"].mark == "redact"


def test_each_changing_act_runs_the_watchs_steps_around_it(fake, monkeypatch):
    from moxi_services import watch

    seen = []
    monkeypatch.setattr(watch, "after_command", lambda *, before: seen.append(before) or [])
    a_timer()
    assert ended(accepted(act("enable", "nightly")))["state"] == "done"
    assert seen == [True, False]
    assert ended(accepted(act("run", "nightly", OTHER_JOB)))["state"] == "done"
    assert seen == [True, False]


DROP_IN = "/home/you/.config/systemd/user/moxi-jotter-relay.service.d/mine.conf"


def a_changed_relay(fake, relay):
    """Module daemon `relay`, approved as Moxi wrote it, then given a drop-in of the
    operator's own that sets a limit."""
    import moxi.units

    fake.with_differs()
    entry = moxi.units.declarations("jotter").daemons["relay"]
    ref = fake.ids("jotter", "relay", "daemon")[-1]
    program = ("/opt/moxi/bin/moxi-jotter-relay",)
    fake.records[("jotter", "relay")] = moxi.units.Written(
        "jotter", "relay", "daemon", "", moxi.units.digest(entry), program,
        "2020-01-01T00:00:00Z", files=((Path(ref), "[Service]\n"),))
    fake.programs[ref] = program
    row = acts.resolve(relay)
    approvals.record(row, approvals.read_digest(row).value, way="terminal", pointer=None,
                     by=approvals.BY_PERSON, block=approvals.read_digest(row).block)
    fake.differences[("jotter", "relay")] = moxi.units.Difference(
        "jotter", "relay", "systemd", files=(moxi.units.DiffFile(
            Path(DROP_IN), ("[Service]", "MemoryMax=1G"), None),))
    return row


@pytest.mark.parametrize("route", ["/api/act", "/api/put-back"])
def test_put_it_back_shows_what_goes_and_puts_it_back(fake, relay, route):
    row = a_changed_relay(fake, relay)
    shown = get("/api/row", f"id={relay}")[1]["put_back"]
    assert shown["why"] is None and shown["digest"] == approvals.read_digest(row).value
    assert {"file": str(Path(DROP_IN)), "text": "MemoryMax=1G", "goes": True,
            "approved": False} in shown["lines"]
    if route == "/api/act":
        answer = act("put_back", relay, digest=shown["digest"])
    else:
        answer = post(route, {"id": relay, "digest": shown["digest"]}, key=KEY)
    found = ended(accepted(answer))
    assert found["state"] == "done", found
    assert ("put_back_whole", "jotter", "relay") in fake.calls
    assert get("/api/row", f"id={relay}")[1]["put_back"] is None


@pytest.mark.parametrize(("approved", "shown"), [
    ("/a:/b", "/a"), ("/a", "/a:/b"), ("/a ", "/a"),
])
def test_put_it_back_marks_only_the_whole_approved_value(approved, shown):
    block = f"  its environment now: PATH={approved}"
    assert pagehandlers._approved(f'Environment="PATH={approved}"', block)
    assert not pagehandlers._approved(f'Environment="PATH={shown}"', block)


def test_put_it_back_does_not_mark_part_of_older_approval_words():
    assert not pagehandlers._approved('Environment="PATH=/a"',
                                      "  its environment now sets PATH=/a:/b")
    assert not pagehandlers._approved("Environment=", "")


def test_put_it_back_marks_a_file_line_as_approved_for_its_path():
    path = str(Path(DROP_IN))
    line = "  MemoryMax=1G "
    block = f"  its file {path} now has: {line}"
    assert pagehandlers._approved(line, block, path=path)
    assert not pagehandlers._approved(line.rstrip(), block, path=path)
    assert not pagehandlers._approved(line, block, path=str(Path(DROP_IN).with_name("other.conf")))


def test_put_it_back_goes_with_the_mark_and_the_drawn_digest_only(fake, relay,
                                                                  monkeypatch):
    row = a_changed_relay(fake, relay)
    drawn = approvals.read_digest(row).value
    assert refused(act("put_back", relay)) == pagehandlers.DIGEST_NEEDED
    assert refused(act("put_back", relay, request="r",
                       digest=drawn)) == pagehandlers.REQUEST_APPROVAL_ONLY
    found = ended(accepted(act("put_back", relay, digest="0" * 64)))
    assert found["state"] == "refused" and "not as the page showed it" in found["lines"][0]
    unmarked(monkeypatch)
    assert get("/api/row", f"id={relay}")[1]["put_back"] == {
        "digest": None, "lines": None, "notes": [], "why": pagehandlers.NO_PUT_BACK_MARK}
    assert refused(act("put_back", relay, OTHER_JOB, digest=drawn)) == pagehandlers.NO_MARK
    assert refused(post("/api/put-back", {"id": relay, "digest": drawn},
                        key=KEY)) == pagehandlers.NO_MARK
    assert not [c for c in fake.calls if c[0] == "put_back_whole"]


def test_a_core_without_differs_gives_no_put_back(fake, relay):
    a_changed_relay(fake, relay)
    del fake.differs
    assert get("/api/row", f"id={relay}")[1]["put_back"] is None
