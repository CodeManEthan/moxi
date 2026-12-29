"""`GET /api/door` over a seeded state folder, with the control socket, tunnel and ui's
check answered through seams: both switch values against each socket answer, tunnel's
three answers, and every fault that needs no call log, with its absence."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from uipage_kit import get, seed_grants

from moxi import ipc
from moxi_connector import uipage, uipagehandlers as h

HOST = "box.tail1234.ts.net"


def entry(state="on", provider="tailscale", port=443, exposure="internet", host=HOST):
    return SimpleNamespace(state=state, provider=provider, port=port, exposure=exposure,
                           host=host)


def status(url=f"https://{HOST}", **kw):
    base = {"pid": 4242, "url": url, "providers": [
        {"module": "comms", "state": "started", "why": None, "tools": ["send"]}],
        "clashes": {}, "withheld": [], "tools": [
            {"name": "send", "provider": "comms", "title": "Send a message"}],
        "rows": [["comms", "ok", "fine"]], "gates": ["comms"]}
    return {**base, **kw}


class World:
    """What the seams answer: the socket, tunnel, which modules are installed, and ui."""

    def __init__(self):
        self.answer: object = NotServing
        self.tunnel: object = h.NONE
        self.installed = {"tunnel": True, "services": False}
        self.line: str | None = None
        self.asked = 0

    def ask(self):
        self.asked += 1
        if isinstance(self.answer, type) and issubclass(self.answer, Exception):
            raise self.answer("x")
        return self.answer


NotServing = ipc.NotServing


@pytest.fixture
def world(monkeypatch, config_file):
    w = World()
    monkeypatch.setattr(h, "_ask_status", w.ask)
    monkeypatch.setattr(h, "tunnel_read", lambda: w.tunnel)
    monkeypatch.setattr(h, "installed", lambda name: w.installed.get(name, False))
    monkeypatch.setattr(h, "elsewhere", lambda: w.line)
    monkeypatch.setattr(h, "_logged", set())
    config_file("enabled = true\n")
    return w


def door() -> dict:
    got = get("/api/door")
    assert set(got) == set(uipage.DOOR)
    return got


def kinds(got) -> list[str]:
    return [f["kind"] for f in got["faults"]]


def fault(got, kind) -> dict:
    [found] = [f for f in got["faults"] if f["kind"] == kind]
    return found


# -- the switch against the socket ---------------------------------------------------------

@pytest.mark.parametrize("switch", [True, False])
@pytest.mark.parametrize("answer, server", [
    ("status", h.ANSWERS), (ipc.NotServing, h.NOBODY), (ipc.Timeout, h.UNKNOWN),
    (OSError, h.UNKNOWN), ("not a status", h.UNKNOWN)])
def test_both_switch_values_against_each_socket_answer(world, config_file, switch, answer,
                                                       server):
    config_file(f"enabled = {'true' if switch else 'false'}\n")
    world.tunnel = entry() if switch else h.NONE
    world.answer = status() if answer == "status" else answer
    got = door()
    assert world.asked == 1 and (got["state"], got["switch"], got["server"]) == (
        "up", switch, server)
    expected = {
        (True, h.ANSWERS): [], (True, h.NOBODY): ["no-answer"],
        (True, h.UNKNOWN): ["unknown"], (False, h.ANSWERS): ["still-on"],
        (False, h.NOBODY): [], (False, h.UNKNOWN): ["unknown"]}[(switch, server)]
    assert kinds(got) == expected


def test_off_reads_off_only_when_nobody_listens(world, config_file):
    config_file("enabled = false\n")
    got = door()
    assert (got["server"], got["faults"], got["tools"]) == (h.NOBODY, [], None)


def test_still_on_names_the_process_and_the_fix(world, config_file):
    config_file("enabled = false\n")
    world.answer = status()
    got = fault(door(), "still-on")
    assert "end process 4242" in got["two"] and got["fix"] == h.REINSTALL


def test_unknown_gives_the_fix_of_each_switch_value(world, config_file):
    world.answer = ipc.Timeout
    world.tunnel = entry()
    assert fault(door(), "unknown")["fix"] == h.ENABLE
    config_file("enabled = false\n")
    world.tunnel = h.NONE
    assert fault(door(), "unknown")["fix"] == h.REINSTALL


def test_with_the_switch_off_only_the_faults_marked_off_show(world, config_file):
    config_file('enabled = false\npublic_url = "https://door.example.com:8443"\n')
    world.answer = status(url="https://elsewhere.example.com", tools=[], gates=[],
                          rows=[["x", "fail", "bad"]])
    assert kinds(door()) == ["still-on"]


# -- the address and tunnel ---------------------------------------------------------------

def test_a_well_door_on_tunnel_has_its_parts_and_no_fault(world):
    world.tunnel = entry()
    world.answer = status()
    seed_grants()
    got = door()
    assert got["faults"] == []
    assert (got["address"], got["served"], got["source"], got["edge"], got["port"]) == (
        f"https://{HOST}", f"https://{HOST}", "tunnel", "tailscale", 443)
    assert (got["tunnel"], got["tunnel_state"], got["reached_ports"]) == ("entry", "on",
                                                                         [443])
    assert got["tools"] == [{"name": "send", "provider": "comms", "title": "Send a message"}]
    assert (got["withheld"], got["gates"], got["elsewhere"]) == ([], ["comms"], None)
    assert got["last_use"]["id"] == "0a0b0c0d" and got["last_use"]["label"] == "desk"
    assert isinstance(got["local_port"], int)


def test_a_typed_address_is_its_source_and_edge(world, config_file):
    config_file('enabled = true\npublic_url = "https://door.example.com"\n')
    world.answer = status(url="https://door.example.com")
    got = door()
    assert (got["source"], got["edge"], got["tunnel"]) == ("public_url", "typed", "none")
    assert got["faults"] == []


@pytest.mark.parametrize("switch, typed, shows", [
    (False, False, True), (False, True, True), (True, False, True), (True, True, False)])
def test_a_tunnel_record_it_cant_read_is_told_from_none(world, config_file, switch, typed,
                                                        shows):
    config_file(f"enabled = {'true' if switch else 'false'}\n"
                + ('public_url = "https://door.example.com"\n' if typed else ""))
    world.tunnel = h.UNREADABLE
    world.answer = status(url="https://door.example.com") if typed else ipc.NotServing
    got = door()
    assert got["tunnel"] == "unreadable" and got["tunnel_state"] is None
    assert ("tunnel-record" in kinds(got)) is shows
    assert "no-address" not in kinds(got)
    world.tunnel = h.NONE
    assert door()["tunnel"] == "none" and "tunnel-record" not in kinds(door())


@pytest.mark.parametrize("tunnel, has_tunnel, typed, fix", [
    (h.NONE, True, "", h.TUNNEL_ADD),
    ("applying", True, "", h.TUNNEL_REPAIR),
    ("removing", True, "", h.TUNNEL_REPAIR),
    (h.NONE, False, "", None),
    (h.NONE, True, "not a url", None),
])
def test_no_address_gives_the_fix_of_its_state(world, config_file, tunnel, has_tunnel,
                                               typed, fix):
    config_file(f'enabled = true\npublic_url = "{typed}"\n' if typed else "enabled = true\n")
    world.tunnel = entry(state=tunnel) if tunnel not in (h.NONE,) else h.NONE
    world.installed["tunnel"] = has_tunnel
    world.answer = status(url=None)
    got = fault(door(), "no-address")
    assert got["fix"] == fix
    assert (h.BY_HAND in got["two"]) is (fix is None)


def test_no_address_needs_none_served(world):
    world.answer = status(url="https://old.example.com")
    assert "no-address" not in kinds(door()) and "other-address" in kinds(door())


@pytest.mark.parametrize("served, words", [("https://old.example.com", "It serves "
                                            "https://old.example.com"),
                                           (None, "It has no address yet")])
def test_a_server_at_another_address(world, served, words):
    world.tunnel = entry()
    world.answer = status(url=served)
    got = fault(door(), "other-address")
    assert got["two"].startswith(words) and "30 s" in got["two"] and got["fix"] is None
    world.installed["services"] = True
    assert fault(door(), "other-address")["fix"] == h.RESTART


def test_no_other_address_while_the_address_cant_be_read(world):
    world.tunnel = h.UNREADABLE
    world.answer = status(url="https://old.example.com")
    assert "other-address" not in kinds(door())


@pytest.mark.parametrize("state, fix", [("on", h.TUNNEL_REMOVE), ("applying", h.TUNNEL_REMOVE),
                                        ("removing", h.TUNNEL_REPAIR)])
def test_an_entry_left_with_the_switch_off_forwards(world, config_file, state, fix):
    config_file("enabled = false\n")
    world.tunnel = entry(state=state)
    got = door()
    assert kinds(got) == ["forwards"] and fault(got, "forwards")["fix"] == fix
    assert got["tunnel_state"] == state


def test_a_port_chat_apps_arent_known_to_reach(world):
    world.tunnel = entry(port=8443)
    world.answer = status(url=f"https://{HOST}:8443")
    got = door()
    assert kinds(got) == ["port"] and fault(got, "port")["one"] == "The address uses port 8443"


# -- what the answering server says ------------------------------------------------------

def test_providers_tools_gates_and_rows(world):
    world.tunnel = entry()
    world.answer = status(
        providers=[{"module": "notes", "state": "failed", "why": "it raised", "tools": []}],
        clashes={"find": ["memory", "notes"]}, tools=[], gates=[],
        rows=[["notes", "fail", "said by the failed provider"], ["tool find", "warn", "x"],
              ["startup", "warn", "a read ran past 60 s"], ["memory", "ok", "fine"]])
    got = door()
    assert kinds(got) == ["provider", "provider", "no-tools", "no-gate", "row"]
    assert got["faults"][0]["one"] == "notes's tools didn't start"
    assert got["faults"][0]["two"] == "it raised"
    assert got["faults"][1]["one"] == "find is declared twice, so neither serves it"
    assert fault(got, "row") == {"kind": "row", "one": "startup",
                                 "two": "a read ran past 60 s", "fix": None}
    assert got["tools"] == [] and got["gates"] == []


# -- where it looks, and what it can't read ----------------------------------------------

def test_a_page_server_in_another_moxi_home_answers_only_that_line(world):
    world.line = "This page reads another Moxi home than your terminal."
    world.answer = status()
    got = door()
    assert got["elsewhere"] == world.line and got["faults"] == []
    assert all(got[key] is None for key in uipage.DOOR_KEYS
               if key not in ("elsewhere", "faults"))
    assert world.asked == 0


def test_the_places_are_the_state_config_and_runtime_dirs_of_each_module(monkeypatch):
    monkeypatch.setattr(h, "installed", lambda name: name == "tunnel")
    env = {"HOME": "/home/you", "XDG_STATE_HOME": "/home/you/.local/state"}
    got = h.places(env)
    assert len(got) == 9 and got["the connector's state folder"].endswith("connector")
    assert "tunnel's runtime folder" in got
    monkeypatch.setattr(h, "installed", lambda name: False)
    assert len(h.places(env)) == 6


def test_settings_that_cant_be_read_are_an_error(world, config_file):
    config_file('port = "not a port"\n')
    got = door()
    assert (got["state"], got["detail"]) == ("error", h.DOOR_SETTINGS)
    assert got["switch"] is None and got["faults"] == []


def test_a_grants_file_it_cant_read_leaves_the_last_use_out(world):
    world.tunnel = entry()
    world.answer = status()
    path = __import__("moxi_connector.grants", fromlist=["x"]).grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{")
    got = door()
    assert got["state"] == "up" and got["last_use"] is None


def test_the_last_use_is_the_grant_used_last(world):
    seed_grants()
    now = time.time()
    from moxi_connector import grants

    store = grants.Store()
    store.note_used("1a1b1c1d", at=now)
    got = door()["last_use"]
    assert (got["id"], got["kind"], got["used"]) == ("1a1b1c1d", "key", now)


def test_a_failure_it_has_no_line_for_names_only_its_class(world, monkeypatch):
    def boom():
        raise RuntimeError("/home/you/secret path")

    monkeypatch.setattr(h, "read_settings", boom)
    got = door()
    assert got["state"] == "error" and "RuntimeError" in got["detail"]
    assert "secret" not in got["detail"]


def test_the_real_socket_is_asked_with_the_switch_off_and_nobody_listens(monkeypatch,
                                                                         config_file):
    monkeypatch.setattr(h, "elsewhere", lambda: None)
    monkeypatch.setattr(h, "tunnel_read", lambda: h.NONE)
    config_file("enabled = false\n")
    asked = []
    real = h.checks.ask
    monkeypatch.setattr(h.checks, "ask", lambda *a, **kw: asked.append(a) or real(*a, **kw))
    got = door()
    assert asked == [("status",)] and got["server"] == h.NOBODY and got["faults"] == []
