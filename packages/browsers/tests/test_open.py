"""`moxi browsers open` and `close`, end to end with the open's own supervisor and a
stand-in browser (`fake_browser.py`): the person's open, an agent's refused open, the
gate, a browser that ends at once, crashes before and after the spawn, and
`repair-audit` with an agent's open in place. The agent's whole open runs where a
separate display can be made."""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import proc

from moxi_browsers import (audit, caller, cli, display, doctor, engines, holds, launch, lock,
                           machine, network, stores, watch)
from moxi_browsers.records import Display, OpenRecord, Owner, stamp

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
            lock.end_recorded(record)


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
    assert "in this version" not in err
    assert not any(words in err for words in launch.NOT_BUILT.values())
    assert f"moxi browsers open work {URL} --person" in err
    assert lock.read_open(account_places, "work") is None
    assert not (Path(added) / "fake-browser.json").exists()


def test_the_doctors_open_row_says_an_agents_open_is_refused_and_why(account_places,
                                                                    monkeypatch):
    off = type("Policy", (), {"guard_profile_open": False})
    row = doctor.check_open(account_places, off)
    assert row.state == "off" and row.detail.startswith("a person's open is available")
    assert "moxi config set browsers guard.profile_open true" in row.fix
    assert "in this version" not in row.detail
    assert not any(words in row.detail for words in launch.NOT_BUILT.values())
    monkeypatch.setattr(watch, "ready", lambda places, session: "no websockets here")
    assert "no websockets here" in doctor.check_open(account_places, off).detail
    monkeypatch.undo()
    real = launch._optional
    monkeypatch.setattr(launch, "_optional",
                        lambda name: None if name == "moxi_browsers.watch" else real(name))
    assert launch.NOT_BUILT["watch"] in doctor.check_open(account_places, off).detail
    ready = type("Ready", (), {"ready": staticmethod(lambda places, session: "")})
    monkeypatch.setattr(launch, "_optional", lambda name: ready)
    monkeypatch.setattr(display, "status", lambda places: display.Status(
        "", available=True, detail="stand-in"))
    row = doctor.check_open(account_places, off)
    assert row.state == "off" and row.detail.endswith("the profile-open guard is off")


PASSWD_TEXT = """root:x:0:0:root:/root:/bin/bash
daemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin
sam:x:1000:1000:Sam:/home/sam:/bin/bash
kim:x:1001:1001::/home/kim:/bin/zsh
builder:x:1002:1002::/var/lib/builder:/usr/sbin/nologin
nobody:x:65534:65534:nobody:/nonexistent:/usr/sbin/nologin
odd line
"""


def test_the_passwd_files_people_are_its_signing_in_accounts_in_the_people_range():
    assert doctor.passwd_people(PASSWD_TEXT, 1000, 60000) == ["kim", "sam"]
    assert doctor.passwd_people(PASSWD_TEXT, 1001, 60000) == ["kim"]
    assert doctor._uid_range("") == (1000, 60000)
    assert doctor._uid_range("# UID_MIN 5\nUID_MIN\t500\nUID_MAX 999\n") == (500, 999)


def test_windows_profile_list_people_are_the_person_sids():
    sids = ["S-1-5-18", "S-1-5-19", "S-1-5-20", "S-1-5-21-1-2-3-1001",
            "S-1-5-21-1-2-3-1001.bak", "S-1-12-1-4-5-6-7"]
    assert doctor.profile_people(sids) == ["S-1-12-1-4-5-6-7", "S-1-5-21-1-2-3-1001"]


def test_counting_people_reads_each_systems_own_list(tmp_path, monkeypatch):
    passwd = tmp_path / "passwd"
    passwd.write_text(PASSWD_TEXT, encoding="utf-8")
    monkeypatch.setattr(doctor, "PASSWD", passwd)
    monkeypatch.setattr(doctor, "LOGIN_DEFS", tmp_path / "no-login.defs")
    assert doctor.count_people("linux") == 2
    monkeypatch.setattr(doctor, "PASSWD", tmp_path / "no-passwd")
    assert doctor.count_people("linux") is None
    entry = lambda name, uid, shell: SimpleNamespace(pw_name=name, pw_uid=uid,
                                                     pw_shell=shell)
    fake_pwd = SimpleNamespace(getpwall=lambda: [
        entry("root", 0, "/bin/sh"), entry("_spotlight", 89, "/usr/bin/false"),
        entry("sam", 501, "/bin/zsh"), entry("kim", 502, "/bin/zsh"),
        entry("nobody", 4294967294, "/usr/bin/false"), entry("nobody", 4294967294,
                                                             "/usr/bin/false")])
    monkeypatch.setitem(sys.modules, "pwd", fake_pwd)
    assert doctor.count_people("darwin") == 2
    monkeypatch.setattr(doctor, "_profile_list", lambda: ["S-1-5-18", "S-1-5-21-1-2-3-500"])
    assert doctor.count_people("win32") == 1

    def unreadable():
        raise OSError("access is denied")

    monkeypatch.setattr(doctor, "_profile_list", unreadable)
    assert doctor.count_people("win32") is None


def test_this_computers_people_can_be_counted():
    count = doctor.count_people()
    assert count is not None and count >= 0


def test_the_doctors_accounts_row_warns_of_other_peoples_accounts_while_agents_may_open(
        account_places, monkeypatch):
    live = SimpleNamespace(profiles=[SimpleNamespace(retired=False)])
    opens = {"state": "ok"}
    monkeypatch.setattr(doctor, "check_open", lambda places, policy: SimpleNamespace(
        state=opens["state"]))
    people = {"count": 3}
    monkeypatch.setattr(doctor, "count_people", lambda: people["count"])
    row = doctor.check_accounts(account_places, live)
    assert row.name == "accounts" and row.state == "warn"
    assert "3 people's accounts" in row.detail and "loopback" in row.detail
    assert "don't let agents open a signed-in profile" in row.fix
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Other people have accounts on this computer, and any of them can reach an agent's "
        "open browser", "On a computer other people have accounts on, don't let agents open "
        "a signed-in profile", None)
    people["count"] = None
    row = doctor.check_accounts(account_places, live)
    assert row.state == "ok" and "can't be counted" in row.detail
    people["count"] = 1
    assert doctor.check_accounts(account_places, live) is None
    people["count"] = 3
    assert doctor.check_accounts(account_places, SimpleNamespace(
        profiles=[SimpleNamespace(retired=True)])) is None
    opens["state"] = "off"
    assert doctor.check_accounts(account_places, live) is None


def test_a_check_with_no_row_adds_none_to_the_doctors_rows(account_places, monkeypatch):
    monkeypatch.setattr(doctor, "of_account", lambda: account_places)
    monkeypatch.setattr("moxi_browsers.settings.read_at",
                        lambda places: SimpleNamespace(profiles=[]))
    monkeypatch.setattr(doctor, "CHECKS", (
        ("none", lambda places, policy: None),
        ("one", lambda places, policy: doctor.Row(doctor.MODULE, "one", "ok", "here"))))
    assert [row.name for row in doctor.rows()] == ["one"]


def test_a_check_that_raises_and_places_that_cant_be_used_fail_with_their_words(
        account_places, monkeypatch):
    from moxi.terminal import pasted_line

    from moxi_browsers.places import NoAccount

    monkeypatch.setattr(doctor, "of_account", lambda: account_places)
    monkeypatch.setattr("moxi_browsers.settings.read_at",
                        lambda places: SimpleNamespace(profiles=[]))

    def broken(places, policy):
        raise RuntimeError("broken")

    monkeypatch.setattr(doctor, "CHECKS", (("one", broken),))
    [row] = doctor.rows()
    assert (row.name, row.state, row.detail) == ("one", "fail", "the check failed: broken")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "This check stopped on an error, so what it checks is not known",
        "Run the check again, and report the error the detail names if it comes back",
        pasted_line(["moxi", "doctor", "browsers"]))

    def no_account():
        raise NoAccount("no home folder", "set HOME")

    monkeypatch.setattr(doctor, "of_account", no_account)
    [row] = doctor.rows()
    assert (row.name, row.state, row.detail, row.fix) == ("places", "fail", "no home folder",
                                                          "set HOME")
    assert (row.problem, row.fix_words, row.fix_command) == (
        "Browsers can't use this account's folders, so it can't read its profiles", None, None)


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


@pytest.mark.parametrize("agent", [True, False], ids=["owning session", "person"])
def test_close_when_the_supervisor_is_gone(run, account_places, added, monkeypatch, agent):
    now = stamp(time.time())
    session_proc = proc.identity(os.getpid())
    assert session_proc is not None
    owner = Owner("agent", session=AGENT.session, harness="claude", session_proc=session_proc)
    record = OpenRecord(profile="work", generation="g1", phase="live", command=session_proc,
                        owner=owner, opened_at=now, browser=session_proc, live_at=now)
    closed = []
    monkeypatch.setattr(launch, "close_browser", lambda found, rec, who: closed.append(rec))
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, record)
    try:
        row = doctor.check_locks(account_places, None)
        assert (row.state, row.problem, row.fix_words, row.fix_command) == (
            "warn", "An agent's browser is still running while its session or supervisor "
            "is gone, so the profile can't open until the browser closes", "Close it first: moxi "
            "browsers close work. The agent session that owns the open can close it "
            "directly if it is still running. For a close from outside that session, "
            f"{doctor.PERSON_RUNS}", None)
        assert run("close", "work", agent=agent)[0] == 0
        assert closed == [record] and lock.read_open(account_places, "work") is None
    finally:
        with lock.profile_mutex(account_places, "work"):
            lock.release(account_places, "work", record.generation)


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
        [kept] = (account_places.state_dir / audit.KEPT_DIR).iterdir()
        assert kept.read_text(encoding="utf-8") == "not a line\n"  # it took no close line
        assert lines(account_places, "close") == []
    finally:
        if browser.poll() is None:
            browser.kill()
            browser.wait()


DISPLAY_UP = display.status().available


@pytest.mark.skipif(not DISPLAY_UP, reason="no separate display can be made here: "
                    + display.status().detail)
def test_an_agents_open_on_its_own_display_reuses_and_closes(run, account_places, store,
                                                             monkeypatch):
    # The supervisor runs in a process of its own, where this test's stand-ins for the
    # network check don't reach: there the real check closes an agent's open of a
    # profile with no recorded network. A profile whose sites are all on this computer
    # has no network to check, so the open stands while the test reuses it.
    assert run("add", "work", "--dir", store, "--engine", "chrome", "--site",
               "localhost")[0] == 0
    url = "http://localhost:9/start"
    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.0)
    monkeypatch.setenv("DISPLAY", ":4242")
    code, out, err = run("open", "work", url, agent=True)
    assert code == 0, err
    record = lock.read_open(account_places, "work")
    assert f"DevTools endpoint {record.endpoint}" in out
    assert record.owner.kind == "agent" and record.display is not None
    started = ran(store)
    assert "--remote-debugging-port=0" in started["argv"]
    assert started["argv"][-1] == launch.BLANK

    def commands():
        log = Path(store) / "fake-devtools.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert until(lambda: {"method": "Page.navigate", "params": {"url": url}} in [
        {key: one[key] for key in ("method", "params")} for one in commands()])
    first = [one["method"] for one in commands()]
    assert first.index("Fetch.enable") < first.index("Runtime.runIfWaitingForDebugger") \
        < first.index("Page.navigate")
    assert started["env"].get("DISPLAY") != ":4242"
    # The supervisor's watches poll every WATCH_S from the first page on: none of them
    # ends the open in a second of polls.
    assert not until(lambda: lines(account_places, "close"), timeout_s=1.0)
    assert proc.alive(record.browser)
    code, out, _ = run("open", "work", url, agent=True)
    assert code == 0 and "is open already" in out
    assert lock.read_open(account_places, "work").generation == record.generation
    assert run("close", "work", agent=True)[0] == 0
    assert not proc.alive(record.browser)
    assert record.display.proc is None or not proc.alive(record.display.proc)
    assert lock.read_open(account_places, "work") is None


@pytest.fixture
def agent_may_open(monkeypatch):
    """An agent's open past the readiness and pace checks, with comms naming the agent
    `agent-x`; its supervisor is a stand-in that records what it was given and fails, so
    no browser starts. Returns what each start was given."""
    given = []

    def start(places, **kw):
        given.append(kw)
        raise launch.LaunchFailed("stand-in supervisor")

    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.0)
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-x")
    monkeypatch.setattr(launch, "start_supervisor", start)
    return given


@pytest.fixture
def live_agent(account_places):
    """Publishes a live agent open of `work` for session s-1 whose browser is a sleeping
    process of the test's own; returns that process."""
    browser = subprocess.Popen([sys.executable, "-c", SLEEPS])
    assert until(lambda: proc.identity(browser.pid) is not None)
    now = stamp(time.time())
    owner = Owner("agent", session="s-1", harness="claude", comms="agent-x",
                  session_proc=proc.identity(os.getpid()))
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, OpenRecord(
            profile="work", generation="g1", phase="live",
            command=proc.ProcId(os.getpid(), 1.0), owner=owner, opened_at=now,
            browser=proc.identity(browser.pid), endpoint="http://127.0.0.1:1", live_at=now))
    yield browser
    if browser.poll() is None:
        browser.kill()
    browser.wait()


def pins(found):
    return [one.gaia for one in stores.pinned(found, "work") or ()]


def test_an_agents_first_signed_in_open_pins_its_accounts_and_carries_its_comms_name(
        run, account_places, added, agent_may_open, monkeypatch):
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 1 and "stand-in supervisor" in err
    assert pins(account_places) == ["111"]
    [given] = agent_may_open
    assert given["owner"].comms == "agent-x" and given["url"] == URL
    assert lines(account_places, "open")[-1].by == "agent-x"
    monkeypatch.setattr(caller, "comms_name", lambda: "")
    assert run("open", "work", URL, agent=True)[0] == 1
    assert agent_may_open[-1]["owner"].comms == ""
    assert lines(account_places, "open")[-1].by == audit.UNKNOWN


def test_a_reuse_leaves_the_pace_clock_to_its_first_page(run, account_places, added,
                                                         live_agent, monkeypatch):
    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-x")
    record = lock.read_open(account_places, "work")
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, dataclasses.replace(record, supervisor=record.browser))
    long_ago = time.monotonic() - 100.0
    launch.pace_path(account_places, "work").parent.mkdir(parents=True, exist_ok=True)
    launch.pace_path(account_places, "work").write_text(json.dumps(
        {"boot": launch._boot(), "at": long_ago}), encoding="utf-8")
    code, out, err = run("open", "work", URL, agent=True)
    assert code == 0 and "is open already" in out, err
    assert launch.pace_left(account_places, "work", 20) == 0
    assert lines(account_places, "open")[-1].detail["reused"] is True


@pytest.mark.parametrize(("listed", "comms"), [
    (["writer"], "agent-x"),
    (["writer"], ""),
    (["writer@proj"], "writer"),
    (["writer"], "writer@proj"),
])
def test_an_agents_open_off_the_profiles_agents_list_is_refused_and_logged(
        run, account_places, added, agent_may_open, monkeypatch, listed, comms):
    cli._write_profile(account_places, "work", agents=listed)
    monkeypatch.setattr(caller, "comms_name", lambda: comms)
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "Nothing was opened" in err, err
    assert f"profile work opens only for the agents its agents list names ({listed[0]})" \
        in err
    assert "[profiles.work] agents" in err and str(account_places.config_file) in err
    assert agent_may_open == [] and stores.pinned(account_places, "work") is None
    assert lock.read_open(account_places, "work") is None
    refused = lines(account_places, "open")[-1]
    assert (refused.result, refused.by, refused.url) == (
        "refused", comms or audit.UNKNOWN, URL)
    assert refused.detail["why"].startswith("profile work opens only for")


@pytest.mark.parametrize(("listed", "comms"), [
    ([], "agent-x"),
    ([], ""),
    (["agent-x"], "agent-x"),
    (["writer", "agent-x@global"], "agent-x"),
    (["agent-x@proj"], "agent-x@proj"),
])
def test_an_agent_the_profiles_agents_list_names_or_any_agent_for_an_empty_list_opens(
        run, account_places, added, agent_may_open, monkeypatch, listed, comms):
    cli._write_profile(account_places, "work", agents=listed)
    monkeypatch.setattr(caller, "comms_name", lambda: comms)
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 1 and "stand-in supervisor" in err, err
    assert len(agent_may_open) == 1


def test_the_persons_open_isnt_held_to_the_agents_list(run, account_places, added,
                                                      monkeypatch):
    cli._write_profile(account_places, "work", agents=["writer"])
    monkeypatch.setattr(caller, "comms_name", lambda: "")
    code, _, err = run("open", "work", URL, "--person")
    assert code == 0, err
    assert lock.read_open(account_places, "work").owner.kind == "person"


def test_a_reuse_by_an_agent_the_list_no_longer_names_is_refused(
        run, account_places, added, live_agent, monkeypatch):
    monkeypatch.setattr(launch, "agent_missing", lambda places, session: [])
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-x")
    cli._write_profile(account_places, "work", agents=["writer"])
    code, out, err = run("open", "work", URL, agent=True)
    assert code == 3 and "is open already" not in out, err
    assert "profile work opens only for the agents" in err
    assert not any(one.detail.get("reused") for one in lines(account_places, "open"))


def test_a_persons_open_pins_nothing(run, account_places, added):
    assert run("open", "work", URL, "--person")[0] == 0
    assert stores.pinned(account_places, "work") is None


def test_an_account_the_pins_dont_name_holds_the_profile_and_ends_its_open(
        run, account_places, added, agent_may_open, live_agent, make_store):
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "is held" in err and "222@example.test" in err
    assert "moxi browsers clear work" in err and agent_may_open == []
    [held] = holds.standing(account_places, "work")
    assert held.reason.startswith(stores.ACCOUNT_REASON)
    assert lines(account_places, "hold")[-1].by == "agent-x"
    assert live_agent.wait(timeout=10) is not None
    assert lock.read_open(account_places, "work") is None
    assert pins(account_places) == ["111"]
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and stores.ACCOUNT_REASON in err


@pytest.fixture
def shown_opens(account_places, live_agent):
    """Gives the live open of `work` a display of its own, and `other`, another profile, a
    live open with one too: each a sleeping process and a private folder. Returns the two
    records, `work`'s first."""
    servers, records = [], []
    mine = lock.read_open(account_places, "work")
    for name, generation in (("work", "g1"), ("other", "g2")):
        server = subprocess.Popen([sys.executable, "-c", SLEEPS])
        servers.append(server)
        assert until(lambda server=server: proc.identity(server.pid) is not None)
        display.generation_dir(account_places, generation).mkdir(parents=True)
        record = dataclasses.replace(
            mine, profile=name, generation=generation,
            browser=mine.browser if name == "work" else None,
            display=Display("fake", proc=proc.identity(server.pid),
                            resources={"generation": generation}))
        with lock.profile_mutex(account_places, name):
            lock.publish(account_places, record)
        records.append(record)
    yield records
    for server in servers:
        if server.poll() is None:
            server.kill()
        server.wait()


def test_an_open_ended_for_its_accounts_cleans_its_own_display_and_logs_its_close(
        run, account_places, added, agent_may_open, shown_opens, make_store):
    work, other = shown_opens
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "is held" in err, err
    [closed] = lines(account_places, "close")
    assert (closed.result, closed.by, closed.profile) == ("done", "agent-x", "work")
    assert closed.detail["generation"] == "g1"
    assert closed.detail["ended"] == (str(work.browser.pid), str(work.display.proc.pid))
    assert closed.detail["why"].startswith("profile work is held: ")
    assert lock.read_open(account_places, "work") is None
    assert not proc.alive(work.browser) and not proc.alive(work.display.proc)
    assert not display.generation_dir(account_places, "g1").exists()
    assert proc.alive(other.display.proc)
    assert display.generation_dir(account_places, "g2").is_dir()
    assert lock.read_open(account_places, "other") == other


def test_an_audit_that_takes_no_line_still_ends_the_open_and_shows_the_hold(
        run, account_places, added, agent_may_open, live_agent, make_store, monkeypatch):
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})

    def full(places, *lines):
        raise OSError("no space left")
    monkeypatch.setattr(audit, "append", full)
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "is held" in err and "222@example.test" in err
    assert live_agent.wait(timeout=10) is not None
    assert lock.read_open(account_places, "work") is None


def test_pins_that_cant_be_read_refuse_an_agents_open(run, account_places, added,
                                                      agent_may_open):
    stores.pin(account_places, "work", [stores.Account("111")])
    stores.pins_path(account_places, "work").write_text("{", encoding="utf-8")
    code, _, err = run("open", "work", URL, agent=True)
    assert code == 3 and "pinned accounts can't be read" in err
    assert agent_may_open == [] and holds.standing(account_places, "work") == ()


def test_a_clear_of_an_account_hold_shows_the_accounts_and_pins_those(
        run, account_places, added, make_store):
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})
    holds.hold(account_places, "work", "a captcha", audit.Who(by="agent-x"))
    code, out, _ = run("clear", "work")
    assert code == 0 and "signed in to profile work's store" not in out
    assert pins(account_places) == ["111"]
    holds.hold(account_places, "work", f"{stores.ACCOUNT_REASON}: 222",
               audit.Who(by="agent-x"))
    code, out, _ = run("clear", "work")
    assert code == 0
    shown = out.index("signed in to profile work's store: 111@example.test (111), "
                      "222@example.test (222); a clear of its account hold pins these")
    assert shown < out.index("cleared 1 hold") < out.index("pinned to work: ")
    assert pins(account_places) == ["111", "222"]
    assert list(lines(account_places, "clear")[-1].detail["pinned"]) == ["111", "222"]
    assert holds.standing(account_places, "work") == ()


@pytest.fixture
def account_hold(run, account_places, added, make_store, monkeypatch):
    """An account hold on `work`, whose store holds 111 and 222 against pins of 111; the
    function given is run between the showing of the accounts and the person's yes."""
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})
    holds.hold(account_places, "work", f"{stores.ACCOUNT_REASON}: 222",
               audit.Who(by="agent-x"))
    real = cli._gate

    def between(meanwhile):
        def gate(words):
            meanwhile()
            return real(words)
        monkeypatch.setattr(cli, "_gate", gate)
    return between


def test_a_clear_refuses_when_an_account_is_added_before_the_yes(
        run, account_places, added, make_store, account_hold):
    account_hold(lambda: make_store(added, {"Default": ["111", "222", "333"]}))
    code, out, err = run("clear", "work")
    assert code == 3 and "222@example.test (222); a clear" in out
    assert "other accounts than were shown (signed in since: 333@example.test (333))" in err
    assert "Nothing was cleared and nothing pinned" in err
    assert pins(account_places) == ["111"]
    assert len(holds.standing(account_places, "work")) == 1
    assert lines(account_places, "clear") == []


def test_a_clear_refuses_when_the_store_cant_be_read_after_the_showing(
        run, account_places, added, account_hold):
    account_hold(lambda: (Path(added) / "Local State").write_text("{", encoding="utf-8"))
    code, out, err = run("clear", "work")
    assert code == 3 and "signed in to profile work's store" in out
    assert "can't be read" in err and "Nothing was cleared and nothing pinned" in err
    assert pins(account_places) == ["111"]
    assert len(holds.standing(account_places, "work")) == 1


def empty(store):
    """Empties the store folder `store`, as the person may to get rid of an account."""
    for one in Path(store).iterdir():
        if one.is_dir():
            shutil.rmtree(one)
        else:
            one.unlink()


def test_a_clear_refuses_a_store_that_cant_be_read_before_the_yes_and_names_the_way_out(
        run, account_places, added, account_hold, monkeypatch):
    (Path(added) / "Local State").write_text("{", encoding="utf-8")
    before = audit.read_history(account_places).lines
    asked = []
    monkeypatch.setattr(cli, "_gate", lambda words: asked.append(words))
    code, out, err = run("clear", "work")
    assert code == 3 and asked == [] and "signed in to profile work's store" not in out
    assert f"{Path(added) / 'Local State'} isn't whole JSON" in err
    assert "Run the clear again once it can be read" in err
    assert "moxi browsers retire work" in err and "add a new one" in err
    assert pins(account_places) == ["111"]
    assert len(holds.standing(account_places, "work")) == 1
    assert audit.read_history(account_places).lines == before


def test_a_clear_of_an_emptied_store_lifts_the_hold_and_pins_no_account(
        run, account_places, added, account_hold):
    empty(added)
    code, out, err = run("clear", "work")
    assert code == 0, err
    assert "signed in to profile work's store: no account; a clear" in out
    assert "cleared 1 hold" in out and "pinned to work: no account" in out
    assert holds.standing(account_places, "work") == ()
    assert stores.pinned(account_places, "work") == ()
    assert list(lines(account_places, "clear")[-1].detail["pinned"]) == []


def test_a_clear_refuses_when_the_store_is_emptied_between_the_showing_and_the_yes(
        run, account_places, added, account_hold):
    account_hold(lambda: empty(added))
    code, out, err = run("clear", "work")
    assert code == 3 and "222@example.test (222); a clear" in out
    assert "signed out since: 111@example.test (111), 222@example.test (222)" in err
    assert "Nothing was cleared and nothing pinned" in err
    assert pins(account_places) == ["111"]
    assert len(holds.standing(account_places, "work")) == 1
    assert lines(account_places, "clear") == []


def test_stop_holds_and_closes_an_open_whose_store_gained_an_account(
        account_places, added, live_agent, make_store, monkeypatch):
    monkeypatch.setattr(launch, "_event_places", lambda: account_places)
    stores.pin(account_places, "work", [stores.Account("111")])
    launch.on_stop(SimpleNamespace(session_id="s-1"))
    assert live_agent.poll() is None and lock.read_open(account_places, "work")
    assert holds.standing(account_places, "work") == ()
    make_store(added, {"Default": ["111", "222"]})
    launch.on_stop(SimpleNamespace(session_id="other"))
    assert live_agent.poll() is None
    launch.on_stop(SimpleNamespace(session_id="s-1"))
    [held] = holds.standing(account_places, "work")
    assert held.reason.startswith(stores.ACCOUNT_REASON)
    assert lines(account_places, "hold")[-1].by == "agent-x"
    assert live_agent.wait(timeout=10) is not None
    assert lock.read_open(account_places, "work") is None


def test_stop_gives_up_its_account_check_on_a_busy_mutex(account_places, added,
                                                         live_agent, make_store,
                                                         monkeypatch):
    monkeypatch.setattr(launch, "_event_places", lambda: account_places)
    stores.pin(account_places, "work", [stores.Account("111")])
    make_store(added, {"Default": ["111", "222"]})
    taken, done = threading.Event(), threading.Event()

    def hold_mutex():
        with lock.profile_mutex(account_places, "work"):
            taken.set()
            done.wait(20)

    holder = threading.Thread(target=hold_mutex)
    holder.start()
    try:
        assert taken.wait(10)
        began = time.monotonic()
        launch.on_stop(SimpleNamespace(session_id="s-1"))
        assert time.monotonic() - began < launch.STOP_MUTEX_S + 2.0
    finally:
        done.set()
        holder.join(10)
    assert holds.standing(account_places, "work") == ()
    assert live_agent.poll() is None and lock.read_open(account_places, "work")
