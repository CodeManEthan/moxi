"""An agent's person act through `moxi browsers`: the request it makes, the person's
answer read with `--request ID`, the state compared under the mutex, the yes used once and
given back, and the person's own command beside it. The launcher is a stand-in
(`FakeLauncher`); nothing reaches anybody."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from moxi import proc

from moxi_browsers import (audit, caller, cli, engines, holds, launch, lock, machine,
                           network, requests, shim, stores)

MACHINE_ID = "0123456789abcdef0123456789abcdef"
AGENT = caller.AgentSession(session="s-1", harness="claude", pid=os.getpid())
NONE_FOUND = caller.Unplaced(reason=caller.NO_SESSION, detail="no session")
FAKE = str(Path(__file__).with_name("fake_browser.py"))
URL = "https://example.com/start"
HOME = network.Route("ipv4", "eth0", "192.0.2.1", "aa:bb:cc:dd:ee:01")
CAFE = network.Route("ipv4", "wlan0", "198.51.100.1", "aa:bb:cc:dd:ee:02")


def until(check, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


@pytest.fixture
def machine_id(monkeypatch):
    """This computer's id, which a test may change."""
    found = {"id": MACHINE_ID}
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(found["id"]))
    return found


@pytest.fixture
def run(account_places, monkeypatch, capsys, machine_id, launcher_stand_in):
    """Runs `moxi browsers` at the made-up account as the person (`agent=False`) or as an
    agent of session s-1 named agent-a; returns the code, output and errors."""
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(engines, "binary", lambda *a, **k: "/made/up/chrome")

    def run(*words, agent=True):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: AGENT if agent else NONE_FOUND)
        code = cli.main([str(word) for word in words])
        out = capsys.readouterr()
        return code, out.out, out.err
    yield run
    root = account_places.state_dir / lock.LOCKS_DIR
    for path in sorted(root.glob("*.json")) if root.is_dir() else []:
        record = lock.read_open(account_places, path.stem)
        if record is not None:
            lock._end_recorded(record)


@pytest.fixture
def fake(launcher_stand_in):
    return launcher_stand_in


@pytest.fixture
def store(account_places, make_store):
    return make_store(account_places.home / "stores" / "work", {"Default": ["111"]})


@pytest.fixture
def added(run, store):
    code, out, err = run("add", "work", "--dir", store, "--engine", "chrome", "--site",
                         "example.com", agent=False)
    assert code == 0, err
    return store


@pytest.fixture
def held(account_places, added):
    """A hold on `work` that an agent set; returns it."""
    return holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-x"))


def request_of(err: str) -> str:
    for line in err.splitlines():
        if "--request " in line:
            return line.rsplit("--request ", 1)[1].split()[0]
    raise AssertionError(f"no request in {err!r}")


def lines(found, act=None):
    return [one for one in audit.read_history(found).lines if act is None or one.act == act]


def standing(found):
    return [one.hold for one in holds.standing(found, "work")]


def asked(run, *words):
    """An agent's command that asks; returns the request's id."""
    code, out, err = run(*words)
    assert code == 75, err
    assert "Nothing has changed yet" in err
    return request_of(err)


# -- asking --------------------------------------------------------------------------------


def test_an_agents_clear_asks_the_person_and_changes_nothing(run, account_places, held,
                                                              fake):
    rid = asked(run, "clear", "work")
    assert standing(account_places) == [held.hold]
    [row] = fake.rows.values()
    assert row["module"] == "browsers" and row["command"] == ["moxi", "browsers", "clear",
                                                              "work"]
    assert row["digest"].startswith("browsers:")
    words = row["words"]
    assert "lift the holds on browser profile work" in words
    assert "command: moxi browsers clear work" in words
    assert f"{held.hold} (a captcha" in words and "111@example.test (111)" in words
    assert "asked from claude session s-1" in words and words.splitlines()[-1].startswith(
        "check: act=")
    last = lines(account_places)[-1]
    assert (last.act, last.result, last.by, last.detail["request"]) == (
        "clear", "refused", "agent-a", rid)
    assert last.approval is None


def test_the_request_and_the_command_after_a_yes_are_the_cores_pasted_lines(run, held):
    from moxi.terminal import pasted_line

    _, _, err = run("clear", "work")
    rid = request_of(err)
    assert pasted_line(["moxi", "browsers", "clear", "work", "--request", rid]) in err
    assert pasted_line(["moxi", "browsers", "clear", "work"]) in err


def test_an_act_that_is_already_so_asks_nothing(run, added, fake):
    code, out, _ = run("clear", "work")
    assert code == 0 and "has no hold" in out
    assert run("retire", "work", agent=False)[0] == 0
    code, out, _ = run("retire", "work")
    assert code == 0 and "retired already" in out
    assert fake.calls == []


def test_asking_again_gives_the_same_request_back(run, held, fake):
    first = asked(run, "clear", "work")
    assert asked(run, "clear", "work") == first
    assert len(fake.rows) == 1


# -- the answer ----------------------------------------------------------------------------


def test_a_yes_does_the_act_once_and_the_audit_keeps_the_answer(run, account_places, held,
                                                                 fake):
    rid = asked(run, "clear", "work")
    fake.answer(rid, "yes", "yes, go ahead")
    code, out, err = run("clear", "work", "--request", rid)
    assert code == 0, err
    assert "cleared 1 hold" in out and standing(account_places) == []
    assert fake.rows[rid]["used"] is True
    [done] = [one for one in lines(account_places, "clear") if one.result == "done"]
    assert (done.by, done.session, done.harness) == ("agent-a", "s-1", "claude")
    assert done.approval.to_dict() == {
        "kind": "request", "pointer": "4611686018427387901", "command": "",
        "request": rid, "words": "yes, go ahead", "answered_by": "claude-app",
        "answered_at": "2026-12-24T10:00:00.000Z"}
    holds.hold(account_places, "work", "another captcha", audit.Who(by="agent-x"))
    code, _, err = run("clear", "work", "--request", rid)
    assert code == 3 and "used already" in err
    assert len(standing(account_places)) == 1


def test_no_answer_yet_waits(run, account_places, held, fake):
    rid = asked(run, "clear", "work")
    code, _, err = run("clear", "work", "--request", rid)
    assert code == 75 and "no answer yet" in err
    assert standing(account_places) == [held.hold]
    assert ("use", "browsers", rid) not in fake.calls


def test_a_no_is_refused_with_the_persons_words(run, account_places, held, fake):
    rid = asked(run, "clear", "work")
    fake.answer(rid, "no", "no, I'll look first")
    code, _, err = run("clear", "work", "--request", rid)
    assert code == 3 and "the person said no, in their words: no, I'll look first" in err
    assert standing(account_places) == [held.hold]
    last = lines(account_places)[-1]
    assert (last.result, last.detail["why"]) == ("refused", "not used: refused")


def test_a_request_not_answered_in_time_is_refused(run, account_places, held, fake):
    rid = asked(run, "clear", "work")
    fake.age(rid)
    code, _, err = run("clear", "work", "--request", rid)
    assert code == 3 and "it was not answered in time" in err
    assert standing(account_places) == [held.hold]


def test_a_yes_past_its_time_is_refused(run, account_places, held, fake):
    rid = asked(run, "clear", "work")
    fake.answer(rid, "yes")
    fake.age(rid)
    code, _, err = run("clear", "work", "--request", rid)
    assert code == 3 and "the person's yes is past its time" in err
    assert standing(account_places) == [held.hold]


def test_a_changed_argument_or_another_act_is_refused(run, account_places, held, fake):
    rid = asked(run, "clear", "work")
    fake.answer(rid, "yes")
    code, _, err = run("clear", "work", "--signed-in-by-hand", "--request", rid)
    assert code == 3 and "another act or other arguments" in err
    code, _, err = run("retire", "work", "--request", rid)
    assert code == 3 and "another act or other arguments" in err
    assert standing(account_places) == [held.hold]
    assert not account_places.config_file.read_text(encoding="utf-8").count("retired")
    assert not fake.rows[rid].get("used")


def test_another_modules_request_and_an_id_that_isnt_there(run, account_places, held,
                                                           fake):
    rid = asked(run, "clear", "work")
    fake.rows[rid]["module"] = "services"
    fake.answer(rid, "yes")
    for request in (rid, "r999"):
        code, _, err = run("clear", "work", "--request", request)
        assert code == 3 and "no request of browsers'" in err
    assert standing(account_places) == [held.hold]


# -- the state compared ----------------------------------------------------------------------


def yes(run, fake, *words):
    rid = asked(run, *words)
    fake.answer(rid, "yes")
    return rid


def stale(run, rid, *words, what):
    code, _, err = run(*words, "--request", rid)
    assert code == 3, err
    assert "doesn't cover this" in err and what in err and "Nothing has changed" in err
    return err


def test_a_hold_lifted_and_set_again_makes_a_clear_stale(run, account_places, held, fake):
    rid = yes(run, fake, "clear", "work")
    assert run("clear", "work", agent=False)[0] == 0
    again = holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-x"))
    stale(run, rid, "clear", "work", what="the holds that stand")
    assert standing(account_places) == [again.hold]
    assert not fake.rows[rid].get("used")
    last = lines(account_places)[-1]
    assert last.result == "refused" and last.detail["why"].startswith("stale: ")


def test_a_changed_config_entry_or_accounts_make_a_clear_stale(run, account_places, held,
                                                              fake, make_store, added):
    rid = yes(run, fake, "clear", "work")
    make_store(added, {"Default": ["111", "333"]})
    stale(run, rid, "clear", "work", what="the accounts signed in to the store")
    make_store(added, {"Default": ["111"]})
    text = account_places.config_file.read_text(encoding="utf-8")
    account_places.config_file.write_text(text.replace('brand = ""', 'brand = "Ada"'),
                                          encoding="utf-8")
    stale(run, rid, "clear", "work", what="the profile's config entry")
    assert standing(account_places) == [held.hold]


def test_a_changed_config_entry_makes_a_retire_stale(run, account_places, added, fake):
    rid = yes(run, fake, "retire", "work")
    text = account_places.config_file.read_text(encoding="utf-8")
    account_places.config_file.write_text(text.replace('brand = ""', 'brand = "Ada"'),
                                          encoding="utf-8")
    stale(run, rid, "retire", "work", what="the profile's config entry")
    assert "retired" not in account_places.config_file.read_text(encoding="utf-8")


def add_words(store):
    return ("add", "work", "--dir", store, "--engine", "chrome", "--site", "example.com")


def test_an_add_asks_and_a_changed_store_or_computer_makes_it_stale(
        run, account_places, store, make_store, fake, machine_id):
    rid = yes(run, fake, *add_words(store))
    assert not account_places.config_file.exists()
    assert audit.read_history(account_places).state == audit.MISSING
    make_store(store, {"Default": ["111", "444"]})
    stale(run, rid, *add_words(store), what="the accounts signed in to the store")
    make_store(store, {"Default": ["111"]})
    machine_id["id"] = "f" * 32
    stale(run, rid, *add_words(store), what="this computer's id")
    machine_id["id"] = MACHINE_ID
    code, out, err = run(*add_words(store), "--request", rid)
    assert code == 0, err
    [line] = lines(account_places, "register")
    assert (line.by, line.result, line.approval.request) == ("agent-a", "done", rid)


@pytest.fixture
def routes(monkeypatch):
    """The web routes this computer reads now, which a test sets."""
    now = {"routes": (HOME,)}
    monkeypatch.setattr(network, "read", lambda **_: network.Reading(now["routes"]))
    return now


def test_a_changed_network_or_recorded_networks_make_record_network_stale(
        run, account_places, added, fake, routes):
    rid = yes(run, fake, "record-network", "work", "--label", "home")
    assert "aa:bb:cc:dd:ee:01" in fake.rows[rid]["words"]
    routes["routes"] = (CAFE,)
    stale(run, rid, "record-network", "work", "--label", "home",
          what="the router of each web route")
    assert run("record-network", "work", "--label", "cafe", agent=False)[0] == 0
    routes["routes"] = (HOME,)
    stale(run, rid, "record-network", "work", "--label", "home",
          what="the profile's recorded networks")
    routes["routes"] = (CAFE,)
    code, out, _ = run("record-network", "work", "--label", "home", "--request", rid)
    assert code == 0 and "records this network already" in out


def test_a_changed_damaged_audit_makes_a_repair_stale(run, account_places, added, fake):
    with audit.audit_path(account_places).open("a", encoding="utf-8") as fh:
        fh.write("garbage\n")
    code, _, err = run("repair-audit")
    assert code == 75 and "would repair" in err
    rid = request_of(err)
    fake.answer(rid, "yes")
    with audit.audit_path(account_places).open("a", encoding="utf-8") as fh:
        fh.write("more garbage\n")
    stale(run, rid, "repair-audit", what="the audit's state")
    assert not audit.read_history(account_places).intact
    rid = yes(run, fake, "repair-audit")
    code, out, err = run("repair-audit", "--request", rid)
    assert code == 0 and "repaired the audit" in out, err
    repaired = lines(account_places, "repair")[-1]
    assert (repaired.by, repaired.approval.request) == ("agent-a", rid)


def test_a_changed_file_among_the_shims_makes_a_shim_stale(run, account_places, fake):
    rid = yes(run, fake, "shim")
    shim_dir = shim.shims_dir(account_places)
    shim_dir.mkdir(parents=True, exist_ok=True)
    (shim_dir / "chrome").write_text("#!/bin/sh\n", encoding="utf-8")
    stale(run, rid, "shim", what="the files in the shim folder")


def test_close_of_another_sessions_open_asks_and_a_new_open_makes_it_stale(
        run, account_places, added, fake):
    from moxi_browsers.records import OpenRecord, Owner, stamp

    def publish(generation):
        now = stamp(time.time())
        owner = Owner("agent", session="s-2", harness="claude", comms="agent-b",
                      session_proc=proc.identity(os.getpid()))
        with lock.profile_mutex(account_places, "work"):
            lock.publish(account_places, OpenRecord(
                profile="work", generation=generation, phase="live",
                command=proc.ProcId(os.getpid(), 1.0), owner=owner, opened_at=now,
                endpoint="http://127.0.0.1:1", live_at=now))

    publish("g1")
    rid = yes(run, fake, "close", "work")
    assert "generation g1, by agent-b" in fake.rows[rid]["words"]
    publish("g2")
    stale(run, rid, "close", "work", what="the open that is live")
    assert lock.read_open(account_places, "work").generation == "g2"


def test_two_requests_for_one_profile_the_first_done_makes_the_second_refuse(
        run, account_places, held, fake):
    clear = yes(run, fake, "clear", "work")
    retire = yes(run, fake, "retire", "work")
    assert run("retire", "work", "--request", retire)[0] == 0
    stale(run, clear, "clear", "work", what="the profile's config entry")
    assert standing(account_places) == [held.hold]


# -- using and giving back -------------------------------------------------------------------


def test_a_change_refused_before_it_was_written_gives_the_yes_back(run, account_places,
                                                                  fake, monkeypatch):
    rid = yes(run, fake, "shim")

    def no_launcher(places, **_):
        raise FileNotFoundError("no launcher to copy")
    monkeypatch.setattr(shim, "install", no_launcher)
    code, _, err = run("shim", "--request", rid)
    assert code == 1 and "nothing was written" in err and f"request {rid} is unused" in err
    assert fake.rows[rid]["used"] is False
    assert not any(one.act == "shim" and one.result == "done" for one in lines(
        account_places))


def test_a_command_that_dies_after_the_mark_leaves_the_yes_used(run, account_places, held,
                                                               fake, monkeypatch):
    rid = yes(run, fake, "clear", "work")

    def dies(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(holds, "clear", dies)
    with pytest.raises(KeyboardInterrupt):
        run("clear", "work", "--request", rid)
    assert fake.rows[rid]["used"] is True
    monkeypatch.undo()


# -- no way to ask ---------------------------------------------------------------------------


TODAY = ("moxi browsers: clear is the person's to approve, and this command runs in claude "
         "session s-1, not at the person's own terminal. Nothing has changed.\n"
         "The person runs it in a terminal window they opened themselves:\n"
         "  moxi browsers clear work\n")


def test_without_the_launcher_the_refusal_is_todays_with_the_reason(run, account_places,
                                                                   held, monkeypatch):
    monkeypatch.setattr(requests, "launcher",
                        lambda: (None, "the launcher is not installed"))
    code, _, err = run("clear", "work")
    assert code == 3
    assert err == TODAY + "No request was made: the launcher is not installed.\n"
    assert standing(account_places) == [held.hold]
    assert lines(account_places)[-1].act == "hold"
    code, _, err = run("clear", "work", "--request", "r1")
    assert code == 3 and err.startswith(TODAY) and "can't be read" in err


def test_with_no_door_the_refusal_is_todays_and_the_untold_row_is_ended(run, held, fake):
    fake.door = False
    code, _, err = run("clear", "work")
    assert code == 3
    assert err == TODAY + "No request was made: no connector identity is set.\n"
    [row] = fake.rows.values()
    assert row["state"] == "ended" and "they run the command themselves" in row["why"]


def test_words_longer_than_the_launcher_takes_ask_nothing(run, held, fake):
    fake.limit = 10
    code, _, err = run("clear", "work")
    assert code == 3 and err.startswith(TODAY) and "the launcher takes 10" in err
    assert fake.rows == {}


# -- the person's own command ----------------------------------------------------------------


def test_the_persons_own_command_acts_at_once_and_a_waiting_request_goes_stale(
        run, account_places, held, fake):
    rid = yes(run, fake, "clear", "work")
    calls = list(fake.calls)
    code, out, _ = run("clear", "work", agent=False)
    assert code == 0 and "cleared 1 hold" in out
    assert fake.calls == calls
    done = [one for one in lines(account_places, "clear") if one.result == "done"][-1]
    assert done.by == "person" and done.approval.kind == "terminal"
    holds.hold(account_places, "work", "a new captcha", audit.Who(by="agent-x"))
    stale(run, rid, "clear", "work", what="the holds that stand")


def test_the_persons_own_command_needs_no_launcher(run, account_places, held, monkeypatch):
    def broken():
        raise AssertionError("the person's command reads no launcher")
    monkeypatch.setattr(requests, "launcher", broken)
    assert run("clear", "work", agent=False)[0] == 0
    assert run("retire", "work", agent=False)[0] == 0


def test_request_is_refused_where_the_act_is_no_person_act(run, added):
    code, _, err = run("open", "work", URL, "--request", "r1")
    assert code == 2 and "--request is for open --person" in err


# -- an approved open for the person -------------------------------------------------------


@pytest.fixture
def stand_in_browser(monkeypatch):
    """The stand-in browser in place of the binary, on no network check."""
    monkeypatch.setattr(network, "problem", lambda *a, **k: "")
    monkeypatch.setattr(network, "check", lambda places, record: "")
    real_argv = launch.browser_argv
    monkeypatch.setattr(launch, "browser_argv", lambda *a, **k: [sys.executable, FAKE]
                        + real_argv(*a, **k)[1:])


def test_an_approved_open_for_the_person_gives_the_agent_no_endpoint(
        run, account_places, added, fake, stand_in_browser):
    rid = yes(run, fake, "open", "work", URL, "--person")
    assert lock.read_open(account_places, "work") is None
    code, out, err = run("open", "work", URL, "--person", "--request", rid)
    assert code == 0, err
    assert "DevTools endpoint http" not in out and "127.0.0.1" not in out
    assert "on the person's own screen" in out and "no DevTools endpoint" in out
    record = lock.read_open(account_places, "work")
    assert record.owner.kind == "person" and record.endpoint == ""
    started = json.loads((Path(added) / "fake-browser.json").read_text(encoding="utf-8"))
    assert not any(word.startswith("--remote-debugging") for word in started["argv"])
    opened = [one for one in lines(account_places, "open") if one.result == "done"][-1]
    assert (opened.by, opened.approval.kind, opened.approval.request) == (
        "agent-a", "request", rid)
    proc.end_tree(record.browser, grace_s=1.0, reap=False)
    assert until(lambda: lines(account_places, "close"))
    closed = lines(account_places, "close")[-1]
    assert (closed.by, closed.approval.request) == ("agent-a", rid)
