"""An agent's whole open with every piece of readiness real: browsers' guard, the network
check and the watch, on routes from a made-up reader, a throwaway store and the stand-in
browser. Only turns' side (its loader and the session's guards), the separate display
and the supervisor's own process are stand-ins: the supervisor runs in a thread here,
so its poll reads the same made-up routes."""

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

from moxi_browsers import (audit, caller, cli, display, engines, guard, launch, lock, machine,
                           network, records, settings, watch)

FAKE = str(Path(__file__).with_name("fake_browser.py"))
MACHINE_ID = "0123456789abcdef0123456789abcdef"
AGENT = caller.AgentSession(session="s-1", harness="claude", pid=os.getpid())
URL = "https://example.com/start"
HOME, CAFE = "0a:1b:2c:3d:4e:5f", "de:ad:be:ef:00:01"
SLEEPS = "import time\ntime.sleep(60)\n"


def until(check, timeout_s=15.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


class Routes:
    """A route reader on one IPv4 router whose link address is `link`."""

    def __init__(self, link):
        self.link = link

    def route(self, family):
        return [(2, "192.168.1.1")] if family == "ipv4" else None

    def neighbour(self, family, router, index):
        return (self.link, network.FRESH)

    def nudge(self, family, router, index):
        pass


class Shown:
    """A separate display that is no display: its children run as plain tied children."""

    def __init__(self, generation):
        self.display = records.Display(provider="fake", resources={"generation": generation})

    def child_env(self, base):
        return display.child_env(base, {"DISPLAY": ":99"})

    def start_child(self, argv, *, env, cwd=None):
        child = proc.tie(list(argv), env=self.child_env(env), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         **({} if sys.platform == "win32" else {"start_new_session": True}))
        return display.Child(child.pid, proc.identity(child.pid), child.lifeline, child)

    def healthy(self):
        return ""

    def close(self):
        pass


@pytest.fixture
def world(account_places, monkeypatch, capsys):
    """`moxi browsers` at the made-up account, the person's or the agent's, with the
    pieces above in place; `world.routes` and `world.polled` are the routes the system
    shows now and the supervisor's poll calls by check."""
    routes = {"now": Routes(HOME)}
    polled = {"network": 0, "watch": 0}
    sleepers, supervisors = [], []
    monkeypatch.setattr(cli, "act_places", lambda: account_places)
    monkeypatch.setattr(cli, "read_places", lambda: account_places)
    monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId(MACHINE_ID))
    monkeypatch.setattr(engines, "binary", lambda *a, **k: "/made/up/chrome")
    monkeypatch.setattr(caller, "comms_name", lambda: "agent-x")
    monkeypatch.setattr(network, "system_reader", lambda system=None: routes["now"])
    monkeypatch.setattr(network, "interface_name", lambda index: f"if{index}")
    monkeypatch.setattr(launch, "pace_left", lambda places, name, gap: 0.0)
    real_argv = launch.browser_argv
    monkeypatch.setattr(launch, "browser_argv", lambda *a, **k: [sys.executable, FAKE]
                        + real_argv(*a, **k)[1:])
    monkeypatch.setattr(display, "status", lambda places=None, **_: display.Status(
        "fake", available=True, detail="a stand-in display"))
    monkeypatch.setattr(display, "start", lambda places, generation, **_: Shown(generation))
    monkeypatch.setattr(guard, "guard_state", lambda env=None: (
        (SimpleNamespace(by=("switch",)), None)
        if settings.read_at(account_places).guard_profile_open else (None, None)))
    session = SimpleNamespace(guards=(guard.GUARD_ID,), close=lambda: None)
    monkeypatch.setattr(guard, "_turns", lambda interface=None: SimpleNamespace(
        find=lambda pid: session))
    for name in polled:
        module = network if name == "network" else watch

        def counted(places, record, _real=module.check, _name=name):
            polled[_name] += 1
            return _real(places, record)
        monkeypatch.setattr(module, "check", counted)

    def start_supervisor(places, *, name, generation, **spec):
        handshake_dir = launch.launch_dir(places, name, generation)
        handshake_dir.mkdir(parents=True, exist_ok=True)
        spec = {"places": launch.places_dict(places), "profile": name,
                "generation": generation, "argv": list(spec["argv"]), "env": dict(spec["env"]),
                "owner": spec["owner"].to_dict(), "command": records.proc_dict(spec["command"]),
                "ready_s": launch.READY_S, "url": spec["url"], "approval": None}
        one = launch.Supervisor(json.loads(json.dumps(spec)), handshake_dir)
        threading.Thread(target=one.run, daemon=True).start()
        supervisors.append(one)
        stand_in = subprocess.Popen([sys.executable, "-c", SLEEPS])
        sleepers.append(stand_in)
        assert until(lambda: proc.identity(stand_in.pid) is not None)
        return proc.identity(stand_in.pid)
    monkeypatch.setattr(launch, "start_supervisor", start_supervisor)

    def run(*words, agent=False):
        monkeypatch.setattr(cli, "_PERSON", lambda: not agent)
        monkeypatch.setattr(cli, "_FIND", lambda: AGENT if agent else caller.Unplaced(
            reason=caller.NO_SESSION, detail="no session"))
        code = cli.main([str(word) for word in words])
        out = capsys.readouterr()
        return code, out.out, out.err
    run.routes, run.polled = routes, polled
    yield run
    for one in supervisors:
        one._end()
    for child in sleepers:
        child.kill()
        child.wait()


@pytest.fixture
def ready(world, account_places, make_store):
    """A profile `work` as the person sets it up: added, on a recorded network, with the
    profile-open guard on."""
    store = make_store(account_places.home / "stores" / "work", {"Default": []})
    assert world("add", "work", "--dir", store, "--engine", "chrome", "--site",
                 "example.com")[0] == 0
    assert world("record-network", "work", "--label", "home")[0] == 0
    with open(account_places.config_file, "a", encoding="utf-8") as fh:
        fh.write("\n[guard]\nprofile_open = true\n")
    assert settings.read_at(account_places).guard_profile_open
    return store


def closes(found):
    return [one for one in audit.read_history(found).lines if one.act == "close"]


def test_an_agents_open_on_a_recorded_network_starts_under_the_watch(world, account_places,
                                                                    ready):
    code, out, err = world("open", "work", URL, agent=True)
    assert code == 0, err
    record = lock.read_open(account_places, "work")
    assert record.owner.kind == "agent" and f"DevTools endpoint {record.endpoint}" in out
    assert watch._ATTACHED.get(record.generation) is not None

    def methods():
        log = Path(ready) / "fake-devtools.jsonl"
        if not log.exists():
            return []
        return [json.loads(line)["method"]
                for line in log.read_text(encoding="utf-8").splitlines()]
    assert until(lambda: "Page.navigate" in methods())
    assert methods().index("Fetch.enable") < methods().index("Page.navigate")
    assert until(lambda: world.polled["network"] >= 2 and world.polled["watch"] >= 2)
    assert world("close", "work", agent=True)[0] == 0
    assert lock.read_open(account_places, "work") is None


def test_the_network_check_in_the_poll_closes_the_browser_on_another_router(
        world, account_places, ready):
    assert world("open", "work", URL, agent=True)[0] == 0
    record = lock.read_open(account_places, "work")
    world.routes["now"] = Routes(CAFE)
    assert until(lambda: lock.read_open(account_places, "work") is None)
    assert not proc.alive(record.browser)
    assert "isn't on one of profile work's networks" in closes(account_places)[-1].detail["why"]


def test_the_watchs_refusal_in_the_poll_closes_the_browser(world, account_places, ready):
    assert world("open", "work", URL, agent=True)[0] == 0
    record = lock.read_open(account_places, "work")
    assert until(lambda: watch._ATTACHED.get(record.generation) is not None)
    watch._ATTACHED[record.generation].fail("a challenge page the watch held")
    assert until(lambda: lock.read_open(account_places, "work") is None)
    assert not proc.alive(record.browser)
    assert "a challenge page the watch held" in closes(account_places)[-1].detail["why"]


def _guard_off(account_places, monkeypatch):
    text = account_places.config_file.read_text(encoding="utf-8")
    account_places.config_file.write_text(text.replace("profile_open = true",
                                                       "profile_open = false"),
                                          encoding="utf-8")


def _drop_networks(text):
    out, skipping = [], False
    for line in text.splitlines(keepends=True):
        if line.strip().startswith("[[profiles.work.networks]]"):
            skipping = True
            continue
        if skipping and line.strip().startswith("["):
            skipping = False
        if not skipping:
            out.append(line)
    return "".join(out)


@pytest.mark.parametrize(("missing", "words"), [
    ("guard off", "the profile-open guard is off"),
    ("no recorded network", "no recorded network"),
    ("another network", "isn't on one of profile work's networks"),
    ("no machine grant", "doesn't open on this computer"),
    ("no display", "no separate display here"),
    ("no watch", "the watch of an agent's pages needs"),
])
def test_an_agents_open_is_refused_with_each_piece_missing_alone(
        world, account_places, ready, monkeypatch, missing, words):
    if missing == "guard off":
        _guard_off(account_places, monkeypatch)
    elif missing == "no recorded network":
        account_places.config_file.write_text(
            _drop_networks(account_places.config_file.read_text(encoding="utf-8")),
            encoding="utf-8")
        assert settings.read_at(account_places).profile("work").networks == ()
    elif missing == "another network":
        world.routes["now"] = Routes(CAFE)
    elif missing == "no machine grant":
        monkeypatch.setattr(machine, "read", lambda **_: machine.MachineId("f" * 32))
    elif missing == "no display":
        monkeypatch.setattr(display, "status", lambda places=None, **_: display.Status(
            "", available=False, detail="no separate display here"))
    else:
        monkeypatch.setattr(watch, "ready", lambda places, session: (
            "the watch of an agent's pages needs the websockets package"))
    code, _, err = world("open", "work", URL, agent=True)
    assert code == 3 and words in err and "Nothing was opened" in err, err
    assert lock.read_open(account_places, "work") is None
    assert not (Path(ready) / "fake-browser.json").exists()
