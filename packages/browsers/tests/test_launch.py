"""Starting a profile's browser: the launch line, its environment, the URL and readiness
checks, pace, and the supervisor with its handshake, run here with a stand-in browser
and, for an agent's open, a stand-in display."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from moxi import proc

from moxi_browsers import audit, display, launch, lock, network, records, settings, watch
from moxi_browsers.records import Display, OpenRecord, Owner, stamp

FAKE = str(Path(__file__).with_name("fake_browser.py"))
SLEEPS = "import time\ntime.sleep(60)\n"


def profile(**fields):
    base = {"name": "work", "engine": "chrome", "store_dir": "/stores/work",
            "sites": ("example.com",), "password_store": "", "extra_args": ()}
    base.update(fields)
    return SimpleNamespace(**base)


POLICY = SimpleNamespace(deny_urls=(), challenge_urls=())


def until(check, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


@pytest.fixture
def started():
    """Starts small sleeping processes for the test and ends them after it."""
    procs = []

    def start():
        child = subprocess.Popen([sys.executable, "-c", SLEEPS])
        procs.append(child)
        assert until(lambda: proc.identity(child.pid) is not None)
        return child, proc.identity(child.pid)
    yield start
    for child in procs:
        child.kill()
        child.wait()


# -- the launch line and its environment ----------------------------------------------------

def test_the_launch_line_holds_browsers_own_switches_and_never_automation():
    found = launch.browser_argv("/opt/chrome", profile(password_store="basic",
                                                        extra_args=("--lang=fr",)),
                                "https://example.com/a", agent=True, system="linux")
    assert found == ["/opt/chrome", "--user-data-dir=/stores/work",
                     "--profile-directory=Default", "--remote-debugging-port=0",
                     "--no-first-run", "--no-default-browser-check",
                     "--disable-blink-features=AutomationControlled", "--no-proxy-server",
                     "--password-store=basic", "--lang=fr", launch.BLANK]
    person = launch.browser_argv("/opt/chrome", profile(password_store="basic"),
                                 "https://example.com", agent=False, system="win32")
    assert person[-1] == "https://example.com"
    assert not any(word.startswith("--remote-debugging") for word in person)
    assert not any("proxy" in word for word in person)
    assert not any(word.startswith("--password-store") for word in person)
    for argv in (found, person):
        assert "--enable-automation" not in argv
        assert not any("headless" in word for word in argv)


def test_the_browsers_env_drops_proxies_and_an_agents_display():
    base = {"PATH": "/bin", "http_proxy": "h", "HTTPS_PROXY": "s", "All_Proxy": "a",
            "no_proxy": "n", "FTP_PROXY": "f", "DISPLAY": ":0", "WAYLAND_DISPLAY": "w",
            "XAUTHORITY": "/x", "LANG": "C"}
    person = launch.browser_env(base, agent=False)
    assert person == {"PATH": "/bin", "DISPLAY": ":0", "WAYLAND_DISPLAY": "w",
                      "XAUTHORITY": "/x", "LANG": "C"}
    assert launch.browser_env(base, agent=True) == {"PATH": "/bin", "LANG": "C"}


def test_a_url_opens_only_on_its_sites_and_off_the_lists():
    one = profile(sites=("example.com", "google.com"))
    assert launch.url_problem("https://www.example.com/x", one, POLICY, person=False) == ""
    assert "no http or https" in launch.url_problem("file:///etc", one, POLICY, person=False)
    assert "none of profile work's sites" in launch.url_problem(
        "https://notexample.com", one, POLICY, person=False)
    page = "https://myaccount.google.com/security"
    assert "agents never open" in launch.url_problem(page, one, POLICY, person=False)
    assert launch.url_problem(page, one, POLICY, person=True) == ""
    frame = "https://www.google.com/sorry/index"
    for person in (False, True):
        assert "challenge page" in launch.url_problem(frame, one, POLICY, person=person)


@pytest.mark.parametrize("url", [
    "https://accounts.google.com\\@example.com/signin/challenge",
    "https://accounts.google.com\\.example.com/",
    "https://example.com/x\\..\\2fa",
    "https://%61ccounts.google.com/x",
    "https://\uff41ccounts.google.com/x",
    "https:example.com/x",
    "https:///example.com/x",
    "https://exam\tple.com/x",
    "https://user@example.com/x",
])
def test_an_address_read_in_two_ways_is_refused_for_both(url):
    one = profile(sites=("example.com", "google.com"))
    for person in (False, True):
        found = launch.url_problem(url, one, POLICY, person=person)
        assert "can't be read in one way" in found
        assert "write it as https://host/path" in found


def test_a_page_reached_by_dot_segments_meets_the_lists():
    one = profile(sites=("example.com",))
    for url in ("https://example.com/x/../2fa", "https://example.com/%2e%2e/2fa"):
        assert "agents never open (/2fa)" in launch.url_problem(url, one, POLICY,
                                                                person=False)
        assert launch.url_problem(url, one, POLICY, person=True) == ""
    for person in (False, True):
        assert "challenge page (/challenge)" in launch.url_problem(
            "https://example.com/x/../challenge", one, POLICY, person=person)


@pytest.mark.parametrize("url", [
    "https://example.com:8443/x",
    "https://example.com./x",
    "https://xn--bcher-kva.example.com/x",
    "https://example.com/caf\u00e9",
    "https://example.com/a%20b",
    "https://example.com/@me?to=a@b.com",
])
def test_an_address_read_in_one_way_opens(url):
    one = profile(sites=("example.com",))
    assert launch.url_problem(url, one, POLICY, person=False) == ""


def test_extra_args_password_store_follows_the_store():
    def check(store, arg, *, signed_in=True):
        return settings.password_store_problem(
            profile(password_store=store, extra_args=(arg,)), signed_in=signed_in)
    assert check("", "--lang=fr") is None
    assert "signed in under kwallet5" in check("kwallet5", "--password-store=basic")
    assert check("kwallet5", "--password-store=kwallet5") is None
    assert "system's own password store" in check("", "--password-store=basic")
    assert check("", "--password-store=basic", signed_in=False) is None
    assert check("basic", "--password-store=basic") is None


# -- an agent's readiness ---------------------------------------------------------------------

def test_an_agents_open_names_each_missing_piece(account_places, monkeypatch):
    monkeypatch.setattr(display, "status", lambda places=None, **_: SimpleNamespace(
        available=False, detail="no separate display"))
    missing = launch.agent_missing(account_places, None)
    assert "browsers has no guard for this harness" in missing[0]
    assert missing[1:] == ["no separate display"]

    def boom(places, session):
        raise RuntimeError("bad")
    modules = {"moxi_browsers.guard": SimpleNamespace(ready=lambda places, session: ""),
               "moxi_browsers.network": SimpleNamespace(ready=boom),
               "moxi_browsers.watch": SimpleNamespace(ready=lambda places, s: "not yet")}
    monkeypatch.setattr(launch, "_optional", modules.get)
    monkeypatch.setattr(display, "status", lambda places=None, **_: SimpleNamespace(
        available=True, detail=""))
    assert launch.agent_missing(account_places, None) == [
        "the network check failed (bad)", "not yet"]


# -- pace -------------------------------------------------------------------------------------

def test_pace_asks_a_whole_gap_after_a_restart_or_a_lost_record(account_places,
                                                                monkeypatch):
    assert launch.pace_left(account_places, "work", 0) == 0
    assert launch.pace_left(account_places, "work", 30) == 30
    left = launch.pace_left(account_places, "work", 30)
    assert 25 < left <= 30
    path = launch.pace_path(account_places, "work")
    path.write_text(json.dumps({"boot": "another-boot", "at": 0.0}), encoding="utf-8")
    assert launch.pace_left(account_places, "work", 30) == 30
    path.write_text("{", encoding="utf-8")
    assert launch.pace_left(account_places, "work", 30) == 30
    path.write_text(json.dumps({"boot": launch._boot(), "at": time.monotonic() - 100}),
                    encoding="utf-8")
    assert launch.pace_left(account_places, "work", 30) == 0
    monkeypatch.setattr(launch, "_boot", lambda: 5000.0)
    launch.mark_open(account_places, "work")
    monkeypatch.setattr(launch, "_boot", lambda: 5300.0)
    assert launch.pace_left(account_places, "work", 30) == 30


# -- the supervisor ---------------------------------------------------------------------------

class FakeDisplay:
    """A separate display that is no display: its children run as plain tied children."""

    def __init__(self):
        self.display = Display(provider="fake", resources={"generation": "g1"})
        self.env = {}
        self.problem = ""
        self.closed = False

    def child_env(self, base):
        return display.child_env(base, {"DISPLAY": ":99"})

    def start_child(self, argv, *, env, cwd=None):
        child = proc.tie(list(argv), env=self.child_env(env), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         **({} if sys.platform == "win32" else {"start_new_session": True}))
        return display.Child(child.pid, proc.identity(child.pid), child.lifeline, child)

    def healthy(self):
        return self.problem

    def close(self):
        self.closed = True


class FakeWatch:
    """A watch that watches nothing: it keeps what it was attached with and asked."""

    def __init__(self, **attached):
        self.attached = attached
        self.went = []
        self.closed = False

    def go(self, url):
        self.went.append(url)

    def problem(self):
        return ""

    def close(self):
        self.closed = True


@pytest.fixture
def supervise(account_places, tmp_path, monkeypatch):
    """Runs one open's supervisor in a thread of this process, an agent's on a stand-in
    display and under a stand-in watch (`attach_failure` makes its attach fail); returns
    the supervisor, its thread and its result list."""
    shown = FakeDisplay()
    monkeypatch.setattr(display, "start", lambda places, generation, **_: shown)
    monkeypatch.setattr(network, "check", lambda places, record: "")
    runs = []

    def attach(places, **attached):
        if supervise.attach_failure:
            raise watch.WatchFailed(supervise.attach_failure)
        return FakeWatch(**attached)
    monkeypatch.setattr(watch, "attach", attach)

    def supervise(owner, *, command=None, ready_s=10.0, mode="", publish=True,
                  url="https://example.com/start"):
        store = tmp_path / "stores" / "work"
        argv = [sys.executable, FAKE] + launch.browser_argv(
            "chrome", profile(store_dir=str(store)), "https://example.com",
            agent=owner.kind == "agent")[1:]
        env = dict(os.environ, FAKE_BROWSER_MODE=mode)
        command = command or proc.identity(os.getpid())
        handshake_dir = launch.launch_dir(account_places, "work", "g1")
        handshake_dir.mkdir(parents=True)
        spec = {"places": launch.places_dict(account_places), "profile": "work",
                "generation": "g1", "argv": argv, "env": env, "owner": owner.to_dict(),
                "command": records.proc_dict(command), "ready_s": ready_s,
                "approval": None, "url": url if owner.kind == "agent" else ""}
        if publish:
            with lock.profile_mutex(account_places, "work"):
                lock.publish(account_places, OpenRecord(
                    profile="work", generation="g1", phase="opening", command=command,
                    owner=owner, opened_at=stamp(time.time())))
        one = launch.Supervisor(json.loads(json.dumps(spec)), handshake_dir)
        result = []
        thread = threading.Thread(target=lambda: result.append(one.run()), daemon=True)
        thread.start()
        runs.append(one)
        return one, thread, result, shown
    supervise.attach_failure = ""
    yield supervise
    for one in runs:
        one._end()


def agent_owner(session_proc):
    return Owner("agent", session="s1", harness="claude", session_proc=session_proc)


def closes(found):
    return [line for line in audit.read_history(found).lines if line.act == "close"]


def test_an_agents_supervisor_answers_its_endpoint_and_closes_when_its_session_ends(
        account_places, supervise, started):
    session, session_proc = started()
    one, thread, result, shown = supervise(agent_owner(session_proc))
    handshake_dir = one.handshake_dir
    assert until(lambda: launch._read_answer(handshake_dir) is not None)
    ready = launch.await_ready(account_places, "work", "g1", proc.identity(os.getpid()))
    port = (one.store / launch.DEVTOOLS_FILE).read_text(encoding="utf-8").split()[0]
    assert ready.endpoint == f"http://127.0.0.1:{port}"
    assert ready.display == shown.display
    ran = json.loads((one.store / "fake-browser.json").read_text(encoding="utf-8"))
    assert ran["env"]["DISPLAY"] == ":99" and ran["argv"][-1] == launch.BLANK
    assert one.watcher.attached["endpoint"] == ready.endpoint
    assert one.watcher.attached["store"] == one.store and one.watcher.went == []
    launch.commit(account_places, "work", "g1")
    assert until(lambda: not handshake_dir.exists())
    assert one.watcher.went == ["https://example.com/start"]
    browser = one.child.proc
    assert proc.alive(browser) and thread.is_alive()
    session.kill()
    session.wait()
    thread.join(timeout=20)
    assert result == [0] and shown.closed and not proc.alive(browser)
    assert one.watcher.closed
    assert lock.read_open(account_places, "work") is None
    assert closes(account_places)[-1].detail["why"] == "the session that opened it ended"


def test_an_agents_browser_whose_watch_cant_attach_fails_and_ends(account_places,
                                                                  supervise, started):
    supervise.attach_failure = "the browser's DevTools socket doesn't answer"
    _, session_proc = started()
    one, thread, result, shown = supervise(agent_owner(session_proc))
    thread.join(timeout=20)
    assert result == [1] and shown.closed and not proc.alive(one.child.proc)
    assert launch._read_answer(one.handshake_dir)["failed"] == (
        "the watch of its pages couldn't be attached (the browser's DevTools socket "
        "doesn't answer)")


def test_a_persons_supervisor_attaches_no_watch(account_places, supervise):
    supervise.attach_failure = "a person's open asks for no watch"
    one, thread, result, _ = supervise(Owner("person"), ready_s=1.0)
    thread.join(timeout=20)
    assert "ready" in launch._read_answer(one.handshake_dir) and one.watcher is None


def test_a_watch_that_answers_a_reason_closes_the_open(account_places, supervise,
                                                       started, monkeypatch):
    calls = []

    def watch(places, record):
        calls.append(record)
        return "the network changed" if len(calls) > 2 else ""
    monkeypatch.setattr(launch, "_watches", lambda: [watch])
    _, session_proc = started()
    one, thread, result, _ = supervise(agent_owner(session_proc))
    assert until(lambda: launch._read_answer(one.handshake_dir) is not None)
    launch.commit(account_places, "work", "g1")
    thread.join(timeout=20)
    assert result == [0] and not proc.alive(one.child.proc)
    assert closes(account_places)[-1].detail["why"] == "the network changed"


def test_a_supervisor_that_gets_no_commit_ends_its_browser(account_places, supervise):
    one, thread, result, shown = supervise(Owner("person"), ready_s=1.0)
    thread.join(timeout=20)
    assert result == [1] and shown.closed is False
    assert not proc.alive(one.child.proc)
    assert "ready" in launch._read_answer(one.handshake_dir)
    assert closes(account_places) == []


def test_a_supervisor_whose_command_ended_before_the_commit_ends_its_browser(
        account_places, supervise, started):
    command, command_proc = started()
    one, thread, result, _ = supervise(Owner("person"), command=command_proc)
    assert until(lambda: launch._read_answer(one.handshake_dir) is not None)
    command.kill()
    command.wait()
    thread.join(timeout=20)
    assert result == [1] and not proc.alive(one.child.proc)


def test_a_browser_that_ends_at_once_fails_naming_its_code(account_places, supervise):
    one, thread, result, _ = supervise(Owner("person"), mode="exit")
    thread.join(timeout=20)
    assert result == [1]
    assert "exit code 7" in launch._read_answer(one.handshake_dir)["failed"]
    with pytest.raises(launch.LaunchFailed, match="exit code 7"):
        launch.await_ready(account_places, "work", "g1", proc.identity(os.getpid()))


def test_a_browser_never_ready_fails_at_the_deadline(account_places, supervise):
    one, thread, result, _ = supervise(Owner("person"), mode="silent", ready_s=1.0)
    thread.join(timeout=20)
    assert result == [1] and not proc.alive(one.child.proc)
    assert "wasn't ready within 1 seconds" in launch._read_answer(one.handshake_dir)["failed"]


def test_the_supervisor_python_starts_with_its_safe_path_option(
        account_places, tmp_path, monkeypatch, started):
    _, command_proc = started()
    lines = []

    def spawn(argv, **kwargs):
        lines.append(list(argv))
        raise OSError("not started in this test")

    monkeypatch.setattr(proc, "spawn", spawn)
    with pytest.raises(launch.LaunchFailed):
        launch.start_supervisor(account_places, name="work", generation="g1",
                                argv=[sys.executable, FAKE], env=dict(os.environ),
                                owner=Owner("person"), command=command_proc)
    [line] = lines
    assert line[:4] == [sys.executable, "-P", "-m", "moxi_browsers.launch"]
    # The same interpreter and options, given a line that reports the flag.
    options = line[:line.index("-m")]
    ran = subprocess.run([*options, "-c", "import sys; print(sys.flags.safe_path)"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0 and ran.stdout.strip() == "True", ran.stderr


def test_a_spec_that_cant_be_read_answers_failed(tmp_path):
    handshake_dir = tmp_path / "launch"
    handshake_dir.mkdir()
    (handshake_dir / launch.SPEC_FILE).write_text("{}", encoding="utf-8")
    assert launch.main([str(handshake_dir)]) == 1
    assert "spec can't be read" in launch._read_answer(handshake_dir)["failed"]
    assert launch.main([]) == 2


def test_a_real_supervisor_ends_its_browser_when_the_command_dies_after_publishing(
        account_places, tmp_path, started):
    command, command_proc = started()
    store = tmp_path / "stores" / "work"
    argv = [sys.executable, FAKE] + launch.browser_argv(
        "chrome", profile(store_dir=str(store)), "https://example.com", agent=False)[1:]
    owner = Owner("person")
    opened = OpenRecord(profile="work", generation="g1", phase="opening",
                        command=command_proc, owner=owner, opened_at=stamp(time.time()))
    with lock.profile_mutex(account_places, "work"):
        lock.publish(account_places, opened)
    supervisor = launch.start_supervisor(
        account_places, name="work", generation="g1", argv=argv, env=dict(os.environ),
        owner=owner, command=command_proc)
    try:
        line = proc.cmdline(supervisor.pid) or []
        assert "-m" in line and "-P" in line[:line.index("-m")], line
        ready = launch.await_ready(account_places, "work", "g1", supervisor)
        with lock.profile_mutex(account_places, "work"):
            lock.publish(account_places, OpenRecord(
                profile="work", generation="g1", phase="live", command=command_proc,
                owner=owner, opened_at=opened.opened_at, supervisor=supervisor,
                browser=ready.browser, live_at=stamp(time.time())))
        assert proc.alive(ready.browser)
        command.kill()
        command.wait()
        assert until(lambda: not proc.alive(supervisor), 20)
        assert until(lambda: not proc.alive(ready.browser), 10)
        found = lock.read_open(account_places, "work")
        assert found.phase == "live" and not lock.owner_alive(found)
        lock.recover(account_places, "work", store, audit.Who())
        assert lock.read_open(account_places, "work") is None
    finally:
        proc.end_tree(supervisor, grace_s=2)
