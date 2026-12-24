"""`moxi browsers open` and `close`, end to end with the open's own supervisor and a
stand-in browser (`fake_browser.py`): the person's open, an agent's refused open, the
gate, a browser that ends at once, crashes before and after the spawn, and
`repair-audit` with an agent's open in place. The agent's whole open runs where a
separate display can be made."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from moxi import proc

from moxi_browsers import (audit, caller, cli, display, doctor, engines, launch, lock,
                           machine, network)
from moxi_browsers.records import OpenRecord, Owner, stamp

FAKE = str(Path(__file__).with_name("fake_browser.py"))
MACHINE_ID = "0123456789abcdef0123456789abcdef"
AGENT = caller.AgentSession(session="s-1", harness="claude", pid=os.getpid())
NONE_FOUND = caller.Unplaced(reason=caller.NO_SESSION, detail="no session")
URL = "https://example.com/start"
SLEEPS = "import time\ntime.sleep(60)\n"


def until(check, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


@pytest.fixture
def run(account_places, monkeypatch, capsys):
    """Runs `moxi browsers` at the made-up account, as the person or as an agent, with
    the stand-in browser in place of the binary; returns the code, output and errors.
    Every open left at the end is ended."""
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(MACHINE_ID))
    monkeypatch.setattr(engines, "binary", lambda *a, **k: "/made/up/chrome")
    monkeypatch.setattr(network, "problem", lambda *a, **k: "")
    monkeypatch.setattr(network, "check", lambda places, record: "")
    real_argv = launch.browser_argv
    monkeypatch.setattr(launch, "browser_argv", lambda *a, **k: [sys.executable, FAKE]
                        + real_argv(*a, **k)[1:])

    def run(*words, agent=False, session=AGENT):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: session if agent else NONE_FOUND)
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
def store(account_places, make_store):
    return make_store(account_places.home / "stores" / "work", {"Default": ["111"]})


@pytest.fixture
def added(run, store):
    code, out, _ = run("add", "work", "--dir", store, "--engine", "chrome", "--site",
                       "example.com")
    assert code == 0, out
    return store


def ran(store) -> dict:
    return json.loads((Path(store) / "fake-browser.json").read_text(encoding="utf-8"))


def lines(found, act):
    return [one for one in audit.read_history(found).lines if one.act == act]


def test_the_persons_open_runs_without_comms_and_their_close_ends_it(
        run, account_places, added, monkeypatch):
    monkeypatch.setitem(sys.modules, "moxi_comms", None)
    monkeypatch.setenv("http_proxy", "http://proxy.test:1")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:2")
    code, out, err = run("open", "work", URL, "--person")
    assert code == 0, err
    assert "on your screen" in out and "moxi browsers close work" in out
    record = lock.read_open(account_places, "work")
    assert record.phase == "live" and record.owner.kind == "person"
    assert record.endpoint == "" and record.display is None and proc.alive(record.browser)
    started = ran(added)
    assert started["argv"][-1] == URL
    assert "--disable-blink-features=AutomationControlled" in started["argv"]
    assert not any(word.startswith("--remote-debugging") or word == "--enable-automation"
                   for word in started["argv"])
    assert not {"http_proxy", "HTTPS_PROXY"} & set(started["env"])
    opened = lines(account_places, "open")[-1]
    assert (opened.result, opened.by, opened.url) == ("done", "person", URL)
    assert opened.approval.command == f"moxi browsers open work {URL} --person"
    assert until(lambda: not launch.launch_dir(account_places, "work",
                                               record.generation).exists())
    assert run("close", "work")[0] == 0
    assert not proc.alive(record.browser) and not proc.alive(record.supervisor)
    assert lock.read_open(account_places, "work") is None
    assert lines(account_places, "close")[-1].by == "person"


def test_an_agents_open_is_refused_naming_what_it_waits_for(run, account_places, added):
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3
    assert "the profile-open guard is off" in err
    assert launch.NOT_BUILT["watch"] in err
    assert launch.NOT_BUILT["network"] not in err
    assert f"moxi browsers open work {URL} --person" in err
    assert lock.read_open(account_places, "work") is None
    assert not (Path(added) / "fake-browser.json").exists()


def test_the_doctors_open_row_says_an_agents_open_is_refused_and_why(account_places,
                                                                    monkeypatch):
    off = type("Policy", (), {"guard_profile_open": False})
    row = doctor.check_open(account_places, off)
    assert row.state == "off" and row.detail.startswith("a person's open is available")
    assert launch.NOT_BUILT["watch"] in row.detail
    ready = type("Ready", (), {"ready": staticmethod(lambda places, session: "")})
    monkeypatch.setattr(launch, "_optional", lambda name: ready)
    monkeypatch.setattr(display, "status", lambda places: display.Status(
        "", available=True, detail="stand-in"))
    row = doctor.check_open(account_places, off)
    assert row.state == "off" and row.detail.endswith("the profile-open guard is off")


def test_an_agents_open_for_the_person_is_withheld_with_the_command(run, account_places,
                                                                     added):
    code, _, err = run("open", "work", URL, "--person", agent=True)
    assert code == 3 and f"moxi browsers open work {URL} --person" in err
    assert lock.read_open(account_places, "work") is None


def test_an_agent_with_no_session_or_off_this_computer_is_refused(run, added, monkeypatch):
    code, _, err = run("open", "work", URL, agent=True, session=NONE_FOUND)
    assert code == 3 and "no agent session" in err
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId("f" * 32))
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "doesn't open on this computer" in err


def test_another_sessions_close_goes_through_the_gate(run, account_places, added):
    assert run("open", "work", URL, "--person")[0] == 0
    record = lock.read_open(account_places, "work")
    code, _, err = run("close", "work", agent=True)
    assert code == 3 and "moxi browsers close work" in err
    assert proc.alive(record.browser)
    assert run("close", "work")[0] == 0
    assert not proc.alive(record.browser)


def test_a_browser_that_ends_at_once_refuses_and_leaves_nothing(run, account_places, added,
                                                               monkeypatch):
    monkeypatch.setenv("FAKE_BROWSER_MODE", "exit")
    code, _, err = run("open", "work", URL, "--person")
    assert code == 1 and "exit code 7" in err
    assert lock.read_open(account_places, "work") is None
    refused = lines(account_places, "open")[-1]
    assert refused.result == "refused" and "exit code 7" in refused.detail["why"]
    assert not (account_places.state_dir / launch.LAUNCH_DIR / "work").exists()


def test_a_url_off_the_sites_or_a_challenge_is_refused(run, account_places, added):
    code, _, err = run("open", "work", "https://elsewhere.test/", "--person")
    assert code == 3 and "none of profile work's sites" in err
    code, _, err = run("open", "work", "https://example.com/sorry/x", "--person")
    assert code == 3 and "challenge page" in err
    assert lock.read_open(account_places, "work") is None


def test_an_agents_pace_gap_past_the_wait_refuses(run, account_places, added,
                                                  monkeypatch):
    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 600.0)
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 75 and "opens again in 600 seconds" in err
    assert lock.read_open(account_places, "work") is None


def test_an_open_left_by_a_command_that_died_before_its_spawn_is_recovered(
        run, account_places, added):
    dead = proc.ProcId(os.getpid(), 1.0)
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, OpenRecord(
            profile="work", generation="old", phase="opening", command=dead,
            owner=Owner("person"), opened_at=stamp(time.time())))
    assert run("open", "work", URL, "--person")[0] == 0
    recovered = lines(account_places, "recover")[-1]
    assert recovered.detail["generation"] == "old"
    assert lock.read_open(account_places, "work").generation != "old"


def test_a_live_open_whose_processes_died_is_recovered(run, account_places, added):
    dead = proc.ProcId(os.getpid(), 1.0)
    now = stamp(time.time())
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, OpenRecord(
            profile="work", generation="old", phase="live", command=dead,
            owner=Owner("person"), opened_at=now, supervisor=dead, browser=dead,
            live_at=now))
    assert run("open", "work", URL, "--person")[0] == 0
    assert lines(account_places, "recover")[-1].detail["generation"] == "old"


def test_the_persons_browser_ending_releases_its_open(run, account_places, added):
    assert run("open", "work", URL, "--person")[0] == 0
    record = lock.read_open(account_places, "work")
    proc.end_tree(record.browser, grace_s=2)
    assert until(lambda: lock.read_open(account_places, "work") is None, 20)
    assert lines(account_places, "close")[-1].detail["why"] == "the browser ended"
    assert until(lambda: not proc.alive(record.supervisor), 10)


def test_a_second_open_while_the_person_has_it_open_is_refused(run, account_places, added):
    assert run("open", "work", URL, "--person")[0] == 0
    code, _, err = run("open", "work", URL, "--person")
    assert code == 3 and "open by the person" in err


def test_repair_audit_ends_an_agents_open_first(run, account_places, added):
    browser = subprocess.Popen([sys.executable, "-c", SLEEPS])
    try:
        assert until(lambda: proc.identity(browser.pid) is not None)
        now = stamp(time.time())
        owner = Owner("agent", session="s-1", harness="claude",
                      session_proc=proc.identity(os.getpid()))
        with lock.profile_mutex(account_places, "work"):
            lock.publish(account_places, OpenRecord(
                profile="work", generation="g1", phase="live",
                command=proc.ProcId(os.getpid(), 1.0), owner=owner, opened_at=now,
                browser=proc.identity(browser.pid), endpoint="http://127.0.0.1:1",
                live_at=now))
        audit.audit_path(account_places).write_text("not a line\n", encoding="utf-8")
        code, _, err = run("repair-audit", agent=True)
        assert code == 3 and browser.poll() is None
        code, out, _ = run("repair-audit")
        assert code == 0 and "closed the agent's browser of work" in out
        assert browser.wait(timeout=10) is not None
        assert lock.read_open(account_places, "work") is None
    finally:
        if browser.poll() is None:
            browser.kill()
            browser.wait()


DISPLAY_UP = display.status().available


@pytest.mark.skipif(not DISPLAY_UP, reason="no separate display can be made here: "
                    + display.status().detail)
def test_an_agents_open_on_its_own_display_reuses_and_closes(run, account_places, added,
                                                             monkeypatch):
    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.0)
    monkeypatch.setenv("DISPLAY", ":4242")
    code, out, err = run("open", "work", URL, agent=True)
    assert code == 0, err
    assert "DevTools endpoint http://127.0.0.1:39217" in out
    record = lock.read_open(account_places, "work")
    assert record.owner.kind == "agent" and record.display is not None
    started = ran(added)
    assert "--remote-debugging-port=0" in started["argv"]
    assert started["env"].get("DISPLAY") != ":4242"
    code, out, _ = run("open", "work", URL, agent=True)
    assert code == 0 and "is open already" in out
    assert lock.read_open(account_places, "work").generation == record.generation
    assert run("close", "work", agent=True)[0] == 0
    assert not proc.alive(record.browser)
    assert record.display.proc is None or not proc.alive(record.display.proc)
    assert lock.read_open(account_places, "work") is None
