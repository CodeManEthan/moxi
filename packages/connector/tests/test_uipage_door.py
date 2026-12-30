"""`GET /api/door` over a seeded state folder, with the control socket, tunnel and ui's
check answered through seams: both switch values against each socket answer, tunnel's
three answers, and every fault that needs no call log, with its absence."""

from __future__ import annotations

import shlex
import sys
import time
from types import SimpleNamespace

import pytest
from uipage_kit import SECRETS, get, log_rows, noon, seed_grants

from moxi import ipc
from moxi.terminal import pasted_line
from moxi_connector import calllog, doctor, uipage, uipagedigest, uipagehandlers as h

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
    monkeypatch.setattr(uipagedigest, "_shared", None)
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
    seed(grant("0a0b0c0d", label="desk", used=time.time() - 5), grant("1a1b1c1d"))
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
    assert kinds(got) == ["edge"]                # no check has run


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


def test_unknown_control_row_level_is_a_fault_like_the_doctors(world, monkeypatch):
    def unexpected_read(*args, **kwargs):
        pytest.fail("The Door must only use its own reads")

    monkeypatch.setattr(doctor, "take", unexpected_read)
    monkeypatch.setattr(calllog, "read_rows", unexpected_read)
    world.tunnel = entry()
    world.answer = status(rows=[["startup", "unrecognized", "a new startup status"]])
    assert fault(door(), "row") == {"kind": "row", "one": "startup",
                                   "two": "a new startup status", "fix": None}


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


# -- stale, grants and reuse -------------------------------------------------------------

OLD = "https://old.example.com/mcp"


def grant(gid, *, label=None, kind="sign-in", app="claude", identity=None, made=None,
          resource=None, revoked=None, revoked_by=None, client="c-1", used=None):
    now = time.time()
    made = now - 100 if made is None else made
    return gid, {"client": "key" if kind == "key" else client, "label": label,
                 "resource": resource or f"https://{HOST}/mcp", "kind": kind,
                 "app": None if kind == "key" else app, "identity": identity, "made": made,
                 "used": used, "refreshed": made, "revoked": revoked,
                 "revoked_by": revoked_by, "tokens": {"access": "f" * 64}}


def seed(*items):
    seed_grants(grants=dict(items), clients={})


def on_well(world):
    world.tunnel = entry()
    world.answer = status()


def test_stale_counts_sign_ins_and_keys_made_under_an_old_address(world):
    on_well(world)
    seed(grant("a1", resource=OLD), grant("a2", resource=OLD, label="phone"),
         grant("k1", kind="key", identity="muse", resource=OLD), grant("a3"))
    got = fault(door(), "stale")
    assert got["one"] == ("2 sign-ins were made under an old address; 1 key was")
    assert "remove the connector in the app" in got["two"]
    assert "make a new one" in got["two"]
    assert got["fix"] == "moxi connector key --identity muse"


def test_stale_with_only_sign_ins_gives_no_command(world):
    on_well(world)
    seed(grant("a1", resource=OLD))
    got = fault(door(), "stale")
    assert got["one"] == "1 sign-in was made under an old address" and got["fix"] is None
    assert "make a new one" not in got["two"]


def test_stale_shows_only_while_the_server_serves_the_address_set(world):
    world.tunnel = entry()
    world.answer = status(url="https://old.example.com")
    seed(grant("a1", resource=OLD))
    assert "stale" not in kinds(door())
    world.answer = ipc.NotServing
    assert "stale" not in kinds(door())
    on_well(world)
    seed(grant("a1", resource=OLD, revoked=time.time(), revoked_by="cli"))
    assert "stale" not in kinds(door())


@pytest.mark.parametrize("label", ["my phone", "it's", 'say "hi"', "$HOME", "back\\slash",
                                   "-dash"])
def test_a_stale_keys_command_runs_as_its_words(world, label):
    on_well(world)
    seed(grant("k1", kind="key", label=label, identity="muse", resource=OLD))
    line = fault(door(), "stale")["fix"]
    flag = [f"--label={label}"] if label.startswith("-") else ["--label", label]
    words = ["moxi", "connector", "key", *flag, "--identity", "muse"]
    assert line == pasted_line(words)
    if sys.platform != "win32":
        assert shlex.split(line) == words


def test_a_grants_file_it_cant_read_is_a_fault_only_while_on(world, config_file):
    on_well(world)
    path = __import__("moxi_connector.grants", fromlist=["x"]).grants_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{")
    got = door()
    assert kinds(got) == ["grants"] and fault(got, "grants")["fix"] is None
    config_file("enabled = false\n")
    world.tunnel = h.NONE
    world.answer = ipc.NotServing
    assert door()["faults"] == []
    assert get("/api/signins")["detail"] == h.GRANTS_UNREADABLE


def test_a_sign_in_revoked_for_reuse_is_named(world):
    on_well(world)
    now = time.time()
    seed(grant("r1", label="phone", revoked=now - 10, revoked_by="refresh-reuse"))
    got = fault(door(), "reuse")
    assert got["one"] == "phone's sign-in was used twice, so it was revoked"
    assert "phone must sign in again" in got["two"] and "shut the door" in got["two"]


def test_reuse_without_a_label_names_the_app_and_its_day(world):
    on_well(world)
    now = time.time()
    seed(grant("r1", app="gemini", revoked=now - 10, revoked_by="refresh-reuse"))
    from moxi import times

    assert fault(door(), "reuse")["one"].startswith(f"Gemini, {times.date(now - 100)}'s ")


@pytest.mark.parametrize("later, shows", [
    (dict(label="phone"), False),
    (dict(label="laptop"), True),
    (dict(label="phone", made_ago=20), True),
    (dict(label="phone", revoked_by="cli"), True),
])
def test_reuse_is_gone_once_the_same_label_signs_in_again(world, later, shows):
    on_well(world)
    now = time.time()
    revoked_by = later.pop("revoked_by", None)
    made = now - later.pop("made_ago", 1)
    again = grant("g2", made=made, revoked=now if revoked_by else None,
                  revoked_by=revoked_by, **later)
    seed(grant("r1", label="phone", made=now - 50, revoked=now - 10,
               revoked_by="refresh-reuse"), again)
    assert ("reuse" in kinds(door())) is shows


@pytest.mark.parametrize("client, shows", [("c-1", False), ("c-2", True)])
def test_reuse_without_a_label_is_gone_once_the_same_client_signs_in(world, client, shows):
    on_well(world)
    now = time.time()
    seed(grant("r1", made=now - 50, revoked=now - 10, revoked_by="refresh-reuse"),
         grant("g2", made=now - 1, client=client))
    assert ("reuse" in kinds(door())) is shows


def test_no_reuse_for_another_revoke_or_with_the_switch_off(world, config_file):
    on_well(world)
    now = time.time()
    seed(grant("r1", label="phone", revoked=now - 10, revoked_by="cli"))
    assert "reuse" not in kinds(door())
    seed(grant("r1", label="phone", revoked=now - 10, revoked_by="refresh-reuse"))
    config_file("enabled = false\n")
    world.answer = ipc.NotServing
    world.tunnel = h.NONE
    assert door()["faults"] == []


# -- the last check and today's burns, from the call log -------------------------------------

CLOUD = "door.example.net"


def checked(url: str, *, passed: bool, failed: str | None = None, unsigned_status=401,
            at: float | None = None) -> None:
    log_rows({"at": time.time() - 30 if at is None else at, "kind": "check", "url": url,
              "passed": passed, "failed": failed, "steps": {},
              "unsigned_status": unsigned_status})


@pytest.fixture
def served(world):
    """On, at tunnel's Tailscale address, served there."""
    world.tunnel = entry()
    world.answer = status()
    return f"https://{HOST}"


def address() -> str:
    return door()["address"]


def test_no_check_has_run(served):
    got = door()
    assert got["last_check"] is None and kinds(got) == []


def test_the_last_check_is_the_newest_of_the_address_set(served):
    url = address()
    checked(url, passed=False, failed="reach", at=time.time() - 300)
    checked(url, passed=True, at=time.time() - 200)
    checked("https://elsewhere.example.com", passed=False, failed="reach")
    got = door()
    assert got["last_check"]["passed"] is True
    assert got["last_check"]["at"] == pytest.approx(time.time() - 200, abs=5)
    assert (got["last_check"]["failed"], got["last_check"]["unsigned_status"]) == (None, 401)
    assert kinds(got) == []


def test_a_failed_check_of_an_address_no_longer_set_is_no_fault(served):
    checked("https://old.example.com/mcp", passed=False, failed="reach")
    got = door()
    assert got["last_check"] is None and kinds(got) == []


@pytest.mark.parametrize("failed, unsigned_status, words", [
    ("register", None, "the connector's server didn't take the check"),
    ("reach", None, "the address didn't reach this connector"),
    ("unsigned", 404, "the call without a sign-in got status 404, not the refusal an app "
                      "needs"),
    ("unsigned", 401, "the call without a sign-in got status 401"),
    ("unsigned", None, "the call without a sign-in didn't connect"),
])
def test_a_failed_check_names_its_step(served, failed, unsigned_status, words):
    checked(address(), passed=False, failed=failed, unsigned_status=unsigned_status)
    got = door()
    assert kinds(got) == ["check"]
    found = fault(got, "check")
    assert found["one"] == "The last check failed" and words in found["two"]
    assert found["fix"] == "moxi connector check"


@pytest.mark.parametrize("status_code", [200, 204])
def test_an_unsigned_call_that_got_a_2xx_is_its_own_fault(served, status_code):
    checked(address(), passed=False, failed="unsigned", unsigned_status=status_code)
    got = door()
    assert kinds(got) == ["unsigned"]
    found = fault(got, "unsigned")
    assert found["one"] == "A call without a sign-in wasn't refused"
    assert f"got status {status_code}" in found["two"] and "shut the door" in found["two"]
    assert found["fix"] == "moxi connector check"


def test_unsigned_comes_before_the_servers_faults(world):
    world.tunnel = entry()
    world.answer = ipc.NotServing
    config = door()
    assert kinds(config) == ["no-answer"]
    checked(f"https://{HOST}/mcp", passed=False, failed="unsigned", unsigned_status=200)
    checked(f"https://{HOST}", passed=False, failed="unsigned", unsigned_status=200)
    assert kinds(door()) == ["unsigned", "no-answer"]


@pytest.mark.parametrize("kind", ["tailscale", "cloudflare", "typed"])
def test_a_failed_check_for_each_kind_of_address(world, config_file, kind):
    if kind == "typed":
        config_file(f'enabled = true\npublic_url = "https://{CLOUD}"\n')
    else:
        world.tunnel = entry(provider=kind, host=HOST if kind == "tailscale" else CLOUD)
    world.answer = status(url=f"https://{HOST if kind == 'tailscale' else CLOUD}")
    checked(address(), passed=False, failed="reach")
    got = door()
    assert kinds(got) == ["check"]               # and no edge: the last check failed


def test_the_check_comes_before_the_port(world):
    world.tunnel = entry(port=8443)
    world.answer = status(url=f"https://{HOST}:8443")
    checked(address(), passed=False, failed="reach")
    assert kinds(door()) == ["check", "port"]


@pytest.mark.parametrize("kind", ["cloudflare", "typed"])
def test_the_edge_says_when_the_last_check_passed_or_that_none_has_run(world, config_file,
                                                                       kind):
    if kind == "typed":
        config_file(f'enabled = true\npublic_url = "https://{CLOUD}"\n')
        one = "You typed the address, so Moxi can't see what stands in front of it"
    else:
        world.tunnel = entry(provider="cloudflare", host=CLOUD)
        one = "Cloudflare stands in front of the address"
    world.answer = status(url=f"https://{CLOUD}")
    found = fault(door(), "edge")
    assert (found["one"], found["two"], found["fix"]) == (one, "No check has run.",
                                                          "moxi connector check")
    checked(address(), passed=True)
    found = fault(door(), "edge")
    assert found["two"].startswith("The last check passed, at ")


def test_tailscale_has_no_edge_fault(served):
    checked(address(), passed=True)
    assert kinds(door()) == []


def test_with_the_switch_off_no_day_file_is_opened(world, config_file, monkeypatch):
    config_file("enabled = false\n")
    checked("https://x.example.com/mcp", passed=False, failed="unsigned", unsigned_status=200)
    log_rows({"at": time.time() - 5, "kind": "code-burned", "misses": 20,
              "dropped": ["desk"]})

    def no(*args, **kwargs):
        raise AssertionError("a day file was opened")

    monkeypatch.setattr(uipagedigest.Digest, "refresh", no)
    monkeypatch.setattr(uipagedigest.Digest, "lines", no)
    got = door()
    assert got["last_check"] is None and kinds(got) == [] and world.asked == 1


def burn(dropped, *, at: float | None = None, misses=(), redeemed: float | None = None):
    t = noon(0) if at is None else at
    rows = [{"at": m, "kind": "code-miss", "client": client, "tries": 3}
            for m, client in misses]
    if redeemed is not None:
        rows.append({"at": redeemed, "kind": "code-redeemed", "label": "x", "client": "c",
                     "app": "claude"})
    rows.append({"at": t, "kind": "code-burned", "misses": 20, "dropped": dropped})
    log_rows(*rows)


def test_a_burn_today_says_who_typed_and_what_was_dropped(served):
    seed_grants()
    at = noon(0)
    burn(["desk", None], at=at, misses=[(at - 30, SECRETS["client"])] * 3
         + [(at - 20, "stranger")] * 2)
    got = door()
    assert kinds(got) == ["stale", "burned"]     # the seed was made under another address
    found = fault(got, "burned")
    assert found["fix"] is None
    assert found["one"].endswith("so desk's code and a code without a label were dropped")
    assert found["two"].startswith("Claude typed 3, an app typed 2, over ")
    assert found["two"].endswith("Nobody got in. "
                                 "Make a new code for each app you still want to sign in.")


def test_a_burn_with_a_code_redeemed_before_it_doesnt_say_nobody_got_in(served):
    at = noon(0)
    burn([], at=at, redeemed=at - 60)
    found = fault(door(), "burned")
    assert found["one"] == "Many wrong sign-in codes were typed"
    assert "Nobody got in" not in found["two"] and found["fix"] is None
    assert "Make a new code" not in found["two"]


@pytest.mark.parametrize(("dropped", "words"), [
    ([None], "so a code without a label was dropped"),
    (["desk", None, None], "so desk's code and 2 codes without a label were dropped"),
], ids=["unlabelled", "labelled-and-unlabelled"])
def test_a_burn_names_codes_without_labels(served, dropped, words):
    burn(dropped)
    found = fault(door(), "burned")
    assert found["one"].endswith(words)
    assert found["fix"] is None
    assert found["two"].endswith("Make a new code for each app you still want to sign in.")


@pytest.mark.parametrize("label", ["two words", "it's", 'say "hi"', "$HOME", "back\\slash",
                                   "-dash"])
def test_a_burned_codes_command_runs_as_it_is(served, label):
    at = noon(0)
    log_rows({"at": at - 1, "kind": "code-minted", "label": label, "identity": None})
    burn([label], at=at)
    found = fault(door(), "burned")
    flag = [f"--label={label}"] if label.startswith("-") else ["--label", label]
    words = ["moxi", "connector", "code", *flag]
    assert found["fix"] == pasted_line(words)
    if sys.platform != "win32":
        assert shlex.split(found["fix"]) == words
    assert found["one"].endswith(f"so {label}'s code was dropped")
    assert "Make a new code" not in found["two"]


def test_a_burn_of_several_labelled_codes_names_them_all(served):
    burn(["desk", "phone"])
    found = fault(door(), "burned")
    assert found["fix"] is None
    assert found["one"].endswith("so the codes of desk and phone were dropped")
    assert found["two"].endswith("Make a new code for each app you still want to sign in.")


def test_a_later_burn_that_dropped_nothing_leaves_the_burn_that_dropped_a_code(served):
    at = noon(0)
    burn(["desk"], at=at)
    burn(["phone"], at=at + 1)
    burn([], at=at + 2)
    assert fault(door(), "burned")["one"].endswith("so phone's code was dropped")


def test_a_burned_codes_command_keeps_the_newest_identity_from_before_the_burn(served):
    at = uipagedigest.bounds(h._today())[0] + 1
    log_rows({"at": at - 3, "kind": "code-minted", "label": "desk", "identity": "old"},
             {"at": at - 2, "kind": "code-minted", "label": "desk", "identity": "muse"},
             {"at": at - 1, "kind": "code-minted", "label": "phone", "identity": "other"},
             {"at": at + 1, "kind": "code-minted", "label": "desk", "identity": "later"})
    burn(["desk"], at=at)
    assert fault(door(), "burned")["fix"] == pasted_line([
        "moxi", "connector", "code", "--label", "desk", "--identity", "muse"])


@pytest.mark.parametrize("expired_mint", [False, True], ids=["missing-mint", "expired-mint"])
def test_a_burned_code_without_a_live_mint_record_gives_no_command(served, expired_mint):
    from moxi_connector.codes import LIFE

    at = noon(0)
    if expired_mint:
        log_rows({"at": at - LIFE, "kind": "code-minted", "label": "desk", "identity": "old"})
    burn(["desk"], at=at)
    found = fault(door(), "burned")
    assert found["fix"] is None
    assert found["two"].endswith("Make a new code for each app you still want to sign in.")


def test_a_burn_of_another_day_is_no_fault(served):
    burn(["desk"], at=time.time() - 3 * 86_400)
    assert kinds(door()) == []


def test_a_burn_comes_before_reuse(served):
    seed_grants()
    from moxi_connector import grants as grants_mod

    grants_mod.Store().revoke("0a0b0c0d", by="refresh-reuse")
    burn(["desk"])
    assert kinds(door()) == ["stale", "burned", "reuse"]
