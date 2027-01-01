"""The gateway's commands, its tunnel declaration, its doctor rows and its settings mark.

The verbs run in process with their seams replaced (the commands they run, the terminal,
the shell's start); the files they read and write are real, under the test's own homes.
"""

from __future__ import annotations

import argparse
import json
import os
import stat
import tomllib
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from gateway_kit import windows_profile_env

from moxi import exit as codes
from moxi import modules
from moxi.paths import Layout
from moxi.terminal import pasted_line
from moxi_ui import cli, settings
from moxi_ui import tunnel as decl
from moxi_ui.gateway import doctor, endpoint, pairing, verbs
from moxi_ui.gateway.address import REFUSED
from moxi_ui.gateway.audit import Audit, read_rows
from moxi_ui.gateway.devices import Devices, devices_path
from moxi_ui.gateway.doctor import Facts

ROOT = Path(__file__).resolve().parents[1]
#: The verbs' own way to tunnel's API, before a test's world replaces it.
TUNNEL_API = verbs._tunnel_api


@dataclass(frozen=True)
class Address:
    """A stand-in for tunnel's `Address`, with the fields the gateway reads."""

    host: str = "box.example.ts.net"
    port: int = 8461
    provider: str = "tailscale"
    exposure: str = "own-devices"
    state: str = "on"
    form: str = "http"
    change: str = "c1"
    retired: bool = False
    target: object = 8461

    @property
    def url(self) -> str:
        return f"https://{self.host}:{self.port}/"


#: A Unix socket's path walk reads user ids; Windows has none, and its gateway takes TCP.
UNIX_SOCKET = pytest.mark.skipif(os.name != "posix",
                                 reason="Windows: the gateway takes TCP, never a socket")

def _not_ready() -> type:
    return modules.load("tunnel", interface=2).api.NotReady


@pytest.fixture
def env(tmp_path):
    """An environment with no Moxi locator, whose runtime directory is its own."""
    shell_env = {"HOME": str(tmp_path / "h"), "XDG_RUNTIME_DIR": str(tmp_path / "r"),
               "XDG_STATE_HOME": str(tmp_path / "s"), **windows_profile_env(tmp_path / "h")}
    os.makedirs(shell_env["XDG_RUNTIME_DIR"], mode=0o700)
    return shell_env


def _ns(**kw) -> argparse.Namespace:
    return argparse.Namespace(**kw)


# --- upstream() -----------------------------------------------------------------------------


def test_upstream_on_tcp_waits_for_a_hold_that_names_a_running_shell(env):
    runtime = Layout("ui").runtime_dir(env, create=True)
    with pytest.raises(_not_ready()) as err:
        decl.upstream(env=env, kind="tcp")
    assert "moxi ui gateway enable" in str(err.value)
    endpoint.write_hold(runtime, 8471, pid=os.getpid())
    assert decl.upstream(env=env, kind="tcp") == "http://127.0.0.1:8471"
    with pytest.raises(_not_ready()):
        decl.upstream(env=env, kind="tcp", running=lambda pid: False)


def test_upstream_refuses_with_the_locator_text_when_the_runtime_dir_moves(env, tmp_path):
    runtime = Layout("ui").runtime_dir(env, create=True)
    endpoint.write_hold(runtime, 8471, pid=os.getpid())
    moved = {**env, "MOXI_UI_RUNTIME_DIR": str(tmp_path / "elsewhere")}
    for kind in ("tcp", "unix"):
        with pytest.raises(_not_ready()) as err:
            decl.upstream(env=moved, kind=kind)
        assert "MOXI_UI_RUNTIME_DIR" in str(err.value)
    assert decl.upstream(env=env, kind="tcp") == "http://127.0.0.1:8471"


@UNIX_SOCKET
def test_upstream_on_a_socket_gives_its_path_only_when_the_path_passes(env, monkeypatch):
    path = endpoint.socket_path(Layout("ui"), env)
    with pytest.raises(_not_ready()) as err:
        decl.upstream(env=env, kind="unix")  # pytest's temp root fails the walk
    assert "the gateway's socket" in str(err.value)
    monkeypatch.setattr(endpoint, "check_socket_path", lambda p: None)
    assert decl.upstream(env=env, kind="unix") == f"unix:{path}"


def test_the_declaration_is_in_the_group_only_tunnel_two_reads():
    from importlib.metadata import entry_points

    targets = {e.name: e.value for e in entry_points(group="moxi.tunnel.targets")}
    old = {e.name for e in entry_points(group="moxi.tunnel")}
    assert targets["ui.gateway"] == "moxi_ui.tunnel:GATEWAY" and "ui.gateway" not in old
    assert decl.GATEWAY["upstream"] == "moxi_ui.tunnel:upstream"
    assert decl.GATEWAY["retired"] == "moxi_ui.tunnel:retired"
    changes = {e.name: e.value for e in entry_points(group="moxi.tunnel.changes")}
    assert changes["ui"] == "moxi_ui.tunnel:on_change"


# --- the change listener and the copy of retired origins ----------------------------------------


def test_the_listener_keeps_every_persistent_origin_and_never_takes_one_out(tmp_path):
    state = tmp_path / "state"
    old, new = Address(port=8461), Address(port=8462)
    decl.on_change("ui/gateway", old, new, state_dir=state)
    decl.on_change("ui/gateway", None, new, state_dir=state)
    decl.on_change("ui/gateway", new, replace(new, form="unix", target="/run/x.sock",
                                              port=8463), state_dir=state)
    decl.on_change("other/thing", Address(port=9000), None, state_dir=state)
    assert decl.read_retired(state) == [{"host": "box.example.ts.net", "port": 8461},
                                        {"host": "box.example.ts.net", "port": 8462}]
    path = decl.retired_path(state)
    if os.name == "posix":  # Windows keeps no mode bits
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    decl.on_change("ui/gateway", new, None, state_dir=state)
    assert len(decl.read_retired(state)) == 2


def test_a_copy_that_cant_be_read_is_never_written_over(tmp_path):
    state = tmp_path / "state"
    path = decl.retired_path(state)
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    with pytest.raises(ValueError):
        decl.on_change("ui/gateway", None, Address(), state_dir=state)
    assert path.read_text() == "{not json"


def test_the_retired_callable_gives_what_tunnel_takes(monkeypatch, tmp_path):
    monkeypatch.setattr(decl, "retired_path", lambda state_dir=None: tmp_path / "r.json")
    decl.add_retired([("Box.Example.ts.net.", 8461)])
    assert decl.retired() == [{"host": "box.example.ts.net", "port": 8461}]


def test_a_new_host_or_provider_marks_devices_paired_elsewhere_stale(tmp_path):
    state = tmp_path / "state"
    devices = Devices.of(state)
    here = devices.add(name="phone", credential=None, public_key=None, sign_count=0,
                       host="box.example.ts.net", provider="tailscale", change="c1")
    decl.on_change("ui/gateway", Address(), Address(port=8470), state_dir=state)
    assert not devices.get(here.id).stale  # a new port keeps the devices
    decl.on_change("ui/gateway", Address(), Address(host="new.example.ts.net"),
                   state_dir=state)
    assert devices.get(here.id).stale
    other = devices.add(name="tablet", credential=None, public_key=None, sign_count=0,
                        host="new.example.ts.net", provider="tailscale", change="c2")
    decl.on_change("ui/gateway", None, Address(host="gw.example.test", provider="cloudflare",
                                               port=443), state_dir=state)
    assert devices.get(other.id).stale


# --- pair, devices, revoke, log -----------------------------------------------------------------


@pytest.mark.parametrize("marked", [False, True])
def test_pair_with_the_shell_stopped_mints_a_code_a_later_shell_redeems(
        env, monkeypatch, marked):
    monkeypatch.setattr(verbs, "_address", lambda: Address())
    monkeypatch.setattr(verbs.terminal, "person", lambda: marked)
    said = []
    assert verbs.cmd_pair(_ns(), said.append, env=env) == 0
    url = said[-1]
    assert url.startswith("https://box.example.ts.net:8461/pair?n=")
    code = url.split("#c=", 1)[1]
    later = pairing.tickets(Layout("ui").runtime_dir(env))
    assert later.redeem_with_person(code) is marked
    assert later.redeem_with_person(code) is None


def test_pair_refuses_with_the_locator_text_and_without_an_address(env, tmp_path, monkeypatch):
    monkeypatch.setattr(verbs, "_address", lambda: Address())
    moved = {**env, "MOXI_UI_HOME": str(tmp_path / "moved")}
    with pytest.raises(cli.Refused, match="MOXI_UI_HOME"):
        verbs.cmd_pair(_ns(), print, env=moved)
    monkeypatch.setattr(verbs, "_address", lambda: None)
    with pytest.raises(cli.Refused, match="moxi ui gateway enable"):
        verbs.cmd_pair(_ns(), print, env=env)


def test_the_tunnel_missing_or_too_old_is_refused_with_its_fix(monkeypatch):
    monkeypatch.setattr(doctor, "tunnel_state", lambda: ("absent", "tunnel isn't installed"))
    with pytest.raises(cli.Refused, match="moxi install ui --with tunnel"):
        verbs._address()
    reason = "moxi-tunnel 0.1.0 offers interfaces {1}; the caller speaks 2"
    monkeypatch.setattr(doctor, "tunnel_state", lambda: ("old", reason))
    monkeypatch.setattr(doctor, "raise_tunnel", lambda: "uv tool upgrade moxi")
    with pytest.raises(cli.Refused) as err:
        verbs._address()
    text = str(err.value)
    assert "too old for the gateway" in text and reason in text
    assert "leaves an installed tunnel as it is" in text and "uv tool upgrade moxi" in text


def _device(state: Path, name: str, *, clock=lambda: 1_794_744_000.0, **kw):
    credential = kw.get("credential")
    return Devices.of(state, clock=clock).add(
        name=name, credential=credential, public_key="AAEC" if credential else None,
        sign_count=0, host="box.example.ts.net", provider="tailscale", change="c1")


@pytest.mark.parametrize(("clock", "stamp"), [
    ("12-hour", "2026-11-15 5:30 PM"),
    ("24-hour", "2026-11-15 17:30"),
])
def test_devices_lists_and_revoke_deletes_and_writes_its_row(clock, stamp):
    from moxi_dev.testing import assert_no_raw_times, time_settings

    time_settings("Asia/Kolkata", clock)
    state = Layout("ui").state_dir()
    one = _device(state, "phone", credential="abc")
    _device(state, "tablet")
    said = []
    verbs.cmd_devices(_ns(), said.append)
    assert len(said) == 2 and one.id in said[0] and "no passkey" in said[1]
    assert f"paired {stamp}, last used {stamp}" in said[0]
    assert_no_raw_times("\n".join(said), clock)
    verbs.cmd_revoke(_ns(id=one.id), said.append)
    assert [(entry.device, entry.credential) for entry in Devices.of(state).read()[1]] == [
        (one.id, one.credential)]
    assert Devices.of(state).get(one.id) is None
    rows = [r for r in read_rows(state) if r.get("kind") == "revoke"]
    assert rows and rows[-1]["device"] == one.id
    with pytest.raises(cli.Refused, match="no paired device"):
        verbs.cmd_revoke(_ns(id="0" * 16), print)


def test_devices_and_revoke_refuse_while_the_device_file_cant_be_read():
    state = Layout("ui").state_dir()
    one = _device(state, "phone")
    path = devices_path(state)
    good = path.read_bytes()
    path.write_bytes(good[:-3])
    said = []
    with pytest.raises(cli.Refused, match="can't be read"):
        verbs.cmd_devices(_ns(), said.append)
    with pytest.raises(cli.Refused, match="can't be read"):
        verbs.cmd_revoke(_ns(id=one.id), said.append)
    assert said == [] and path.read_bytes() == good[:-3]
    assert not [r for r in read_rows(state) if r.get("kind") == "revoke"]


def test_a_new_address_leaves_a_device_file_that_cant_be_read_as_it_is(tmp_path, caplog):
    state = tmp_path / "state"
    _device(state, "phone")
    path = devices_path(state)
    broken = path.read_bytes()[:-3]
    path.write_bytes(broken)
    decl.on_change("ui/gateway", Address(), Address(host="new.example.ts.net"),
                   state_dir=state)
    assert path.read_bytes() == broken
    assert any("can't be read" in record.getMessage() for record in caplog.records)


@pytest.mark.parametrize(("clock", "stamp"), [
    ("12-hour", "2026-11-15 6:42:30 PM"),
    ("24-hour", "2026-11-15 18:42:30"),
])
def test_log_prints_the_rows_plain_and_as_json(capsys, monkeypatch, clock, stamp):
    from moxi_dev.testing import assert_no_raw_times, time_settings

    time_settings("Asia/Kolkata", clock)
    row = {"at": "2026-11-15T13:12:30.000Z", "kind": "held", "reason": "port taken"}
    monkeypatch.setattr("moxi_ui.gateway.audit.read_rows", lambda *args, **kwargs: iter([row]))
    assert cli.main(["gateway", "log", "--json", "--days", "2"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert json.loads(lines[-1]) == row
    assert cli.main(["gateway", "log"]) == 0
    shown = capsys.readouterr().out
    assert shown == f"{stamp} held reason=port taken\n"
    assert_no_raw_times(shown, clock)
    assert cli.main(["gateway", "log", "--days", "0"]) == 1


# --- on, off ------------------------------------------------------------------------------------


class Tunnel:
    """A stand-in for tunnel's API in this process: `add` and `remove` call `confirm` with
    their lines, as tunnel's acts do, and refuse on a no in tunnel's words. With `replan`,
    the plan changes under the lock after a yes, and `confirm` is called again with its new
    lines, as tunnel's acts call it."""

    LINES = ["HTTPS certificates publish the machine name.", "Paired devices keep this address."]

    def __init__(self, *, fails=None, replan=False, lines=None):
        self.acts: list[tuple[str, str, str]] = []
        self.fails = fails
        self.replan = replan
        self.lines = list(lines or self.LINES)
        #: Interface 2's own name, which the verbs read tunnel's error family from.
        self.NotReady = _tunnel_errors().NotReady

    def _act(self, verb, module, name, confirm):
        if self.fails is not None:
            raise self.fails
        if not confirm(list(self.lines)):
            raise _tunnel_errors().Refused("not confirmed; nothing was changed",
                                           "run it again and answer y, or add --yes")
        if self.replan and not confirm([*self.lines, "Port 8462 now, since 8461 was taken."]):
            raise _tunnel_errors().Refused("not confirmed; nothing was changed",
                                           "run it again and answer y, or add --yes")
        self.acts.append((verb, module, name))

    def add(self, module, name, *, confirm):
        self._act("add", module, name, confirm)
        return Address(exposure="tailnet")

    def remove(self, module, name, *, confirm):
        self._act("remove", module, name, confirm)


def _tunnel_errors():
    return modules.load("tunnel", interface=2).api


class World:
    """The seams `on` and `off` reach, recorded. `exits` is the child's exit code, or one
    per command (`config`, `tunnel`)."""

    def __init__(self, monkeypatch, env, *, address=None, kind="tcp", extra=True,
                 state=("current", None), answer=True, shell="up", person=True,
                 exits=0, applied=(), tunnel=None, switch_was=False, shell_was=False):
        self.ran: list[list[str]] = []
        self.tunnel = tunnel or Tunnel()
        self.person_tests = 0
        #: What the verbs set in this process: each call's arguments and its `by`.
        self.switched: list[tuple] = []
        #: What the verbs unset in this process, each call's arguments and its `by`.
        self.unset: list[tuple] = []
        #: How many times a shell was stopped.
        self.stopped = 0
        self.started = 0
        self.address = address
        runtime = Layout("ui").runtime_dir(env, create=True)
        self.runtime = runtime
        self.exits = exits if isinstance(exits, dict) else {"config": exits, "tunnel": exits}
        monkeypatch.setattr(verbs, "_run", self._run)
        monkeypatch.setattr(verbs, "_tunnel_api", lambda: self.tunnel)

        def person_test():
            self.person_tests += 1
            return person

        monkeypatch.setattr(verbs.terminal, "person", person_test)
        monkeypatch.setattr(verbs.core_config, "set_value", lambda module, key, value, *, by: (
            self.switched.append((module, key, value, by)) or list(applied)))
        monkeypatch.setattr(verbs.core_config, "unset", lambda module, key, *, by: (
            self.unset.append((module, key, by)) or []))
        monkeypatch.setattr(verbs, "_switch_on", lambda: switch_was, raising=False)
        monkeypatch.setattr(verbs, "_shell_up", lambda: shell_was, raising=False)
        monkeypatch.setattr(verbs, "_stop_shell", self._stop, raising=False)

        def ask(question):
            self.asked.append(question)
            if isinstance(answer, BaseException):
                raise answer
            return answer

        monkeypatch.setattr(verbs, "_ask", ask)
        monkeypatch.setattr(verbs, "_layout", lambda: SimpleNamespace(
            runtime_dir=lambda e=None, create=False: runtime))
        monkeypatch.setattr(endpoint, "resolve_kind", lambda name, passed=(): kind)
        monkeypatch.setattr(doctor, "tunnel_state", lambda: state)
        monkeypatch.setattr("moxi_ui.gateway.listener.extra_installed", lambda: extra)
        monkeypatch.setattr("moxi_ui.gateway.listener.read_tunnel",
                            lambda: SimpleNamespace(address=self.address, reason=None))
        monkeypatch.setattr(cli, "ensure_shell", lambda port, say=print: (
            SimpleNamespace(port=port) if shell == "up" else None))
        monkeypatch.setattr(cli, "_units_start", self._start)
        monkeypatch.setattr(cli, "_wait_up", lambda s: SimpleNamespace())
        monkeypatch.setattr(verbs, "_doctor_text", lambda: "the doctor's text")
        monkeypatch.setattr(verbs, "HOLD_WAIT", 0.3)
        self.asked: list[str] = []

    def _run(self, argv):
        self.ran.append(list(argv))
        return self.exits[argv[4]]

    def _stop(self, say):
        self.stopped += 1
        say("the shell is stopping")

    def _start(self):
        self.started += 1
        return [SimpleNamespace(ok=True, lines=["started moxi-ui-shell"])]

    def words(self) -> list[list[str]]:
        return [argv[4:] for argv in self.ran]


def test_on_checks_in_order_and_names_each_fix(env, tmp_path, monkeypatch):
    World(monkeypatch, env, extra=False)
    with pytest.raises(cli.Refused, match="MOXI_UI_HOME"):
        verbs.cmd_enable(_ns(), print, env={**env, "MOXI_UI_HOME": str(tmp_path / "m")})
    with pytest.raises(cli.Refused, match="moxi install ui --with gateway"):
        verbs.cmd_enable(_ns(), print, env=env)
    World(monkeypatch, env, state=("absent", "tunnel isn't installed"))
    with pytest.raises(cli.Refused, match="moxi install ui --with tunnel"):
        verbs.cmd_enable(_ns(), print, env=env)
    if os.name == "posix":  # Windows' gateway takes TCP, never a socket path
        world = World(monkeypatch, env, kind="unix")
        world.runtime.chmod(0o777)
        with pytest.raises(cli.Refused, match="the gateway's socket"):
            verbs.cmd_enable(_ns(), print, env=env)
        assert world.ran == [] and world.switched == []  # nothing set, nothing started


#: The switch as `on` sets it for the person, in its own process.
SET = ("ui", "gateway.enabled", True, "moxi ui gateway enable")
#: `on`'s child for any other run, which the core's fence judges.
SET_CHILD = ["config", "set", "--", "ui", "gateway.enabled", "true"]


def test_on_sets_the_switch_starts_the_shell_waits_for_the_hold_then_adds_the_entry(
        env, monkeypatch):
    world = World(monkeypatch, env, shell="socket")
    endpoint.write_hold(world.runtime, 8461, pid=os.getpid())
    said = []
    assert verbs.cmd_enable(_ns(), said.append, env=env) == 0
    assert world.switched == [SET]
    # For the person the entry is added in this process: no child at all.
    assert world.ran == [] and world.tunnel.acts == [("add", "ui", "gateway")]
    assert world.started == 1  # the socket held the port, so the unit was started
    assert world.person_tests == 1
    world.address = Address()
    world.ran.clear()
    assert verbs.cmd_enable(_ns(), said.append, env=env) == 0
    assert world.switched == [SET, SET] and world.words() == []
    assert said[-1] == "the gateway is on at https://box.example.ts.net:8461/"


def test_on_from_a_run_that_is_not_the_persons_sets_nothing_itself_and_stops_at_the_refusal(
        env, monkeypatch):
    world = World(monkeypatch, env, person=False, exits=codes.REFUSED, shell="socket")
    endpoint.write_hold(world.runtime, 8461, pid=os.getpid())
    with pytest.raises(cli.Refused, match="`moxi ui gateway enable` at their own terminal") as no:
        verbs.cmd_enable(_ns(), print, env=env)
    assert no.value.code == codes.REFUSED
    assert world.switched == [] and world.words() == [SET_CHILD] and world.started == 0


def test_on_from_a_run_that_is_not_the_persons_goes_on_when_the_core_lets_the_set_pass(
        env, monkeypatch):
    # The core refuses only a turn-on, so a gateway that is on already passes.
    world = World(monkeypatch, env, person=False, address=Address())
    endpoint.write_hold(world.runtime, 8461, pid=os.getpid())
    assert verbs.cmd_enable(_ns(), print, env=env) == 0
    assert world.switched == [] and world.words() == [SET_CHILD]


def test_on_stops_when_the_shells_unit_could_not_be_applied(env, monkeypatch):
    world = World(monkeypatch, env, applied=[SimpleNamespace(ok=False)], shell="socket")
    with pytest.raises(cli.Refused, match="gateway.enabled is set, and applying"):
        verbs.cmd_enable(_ns(), print, env=env)
    assert world.switched == [SET] and world.ran == [] and world.started == 0


def test_on_stops_with_the_doctors_text_when_no_hold_comes(env, monkeypatch):
    world = World(monkeypatch, env)
    with pytest.raises(cli.Refused, match="the doctor's text"):
        verbs.cmd_enable(_ns(), print, env=env)
    assert ["tunnel", "add", "ui/gateway"] not in world.words()


#: `on`'s and `off`'s children for the entry, for a run that isn't the person's.
ADD_CHILD = ["tunnel", "add", "ui/gateway"]
REMOVE_CHILD = ["tunnel", "remove", "ui/gateway"]
UNSET_CHILD = ["config", "unset", "--", "ui", "gateway.enabled"]


def _on(world, said=None, env=None) -> int:
    endpoint.write_hold(world.runtime, 8461, pid=os.getpid())
    return verbs.cmd_enable(_ns(), (said if said is not None else []).append, env=env)


def test_on_for_the_person_shows_tunnels_lines_asks_once_and_says_the_address(
        env, monkeypatch):
    world = World(monkeypatch, env)
    said = []
    assert _on(world, said, env) == 0
    assert world.asked == [verbs.ADD_QUESTION]
    assert said[-3:-1] == Tunnel.LINES
    # The address as tunnel gave it, with its exposure, not the reach the target declared.
    assert said[-1] == "ui/gateway: https://box.example.ts.net:8461/ (tailnet)"
    assert world.tunnel.acts == [("add", "ui", "gateway")] and world.ran == []
    assert world.unset == [] and world.stopped == 0  # a yes acted on keeps what it turned on


def test_on_for_the_person_and_a_no_changes_nothing_and_exits_as_tunnel_does(
        env, monkeypatch, capsys):
    world = World(monkeypatch, env, answer=False)
    assert _on(world, env=env) == codes.REFUSED
    assert world.asked == [verbs.ADD_QUESTION] and world.tunnel.acts == []
    err = capsys.readouterr().err.splitlines()
    assert err == ["moxi tunnel add: not confirmed; nothing was changed",
                   "  fix: run it again and answer y, or add --yes"]
    assert world.ran == []


#: The switch as a no puts it back, when `enable` turned it on itself.
UNSET = ("ui", "gateway.enabled", "moxi ui gateway enable")


@pytest.mark.parametrize(("switch_was", "shell_was"), [(False, False), (True, False),
                                                       (True, True)])
def test_on_and_a_no_puts_back_only_what_this_command_turned_on(
        env, monkeypatch, switch_was, shell_was):
    world = World(monkeypatch, env, answer=False, switch_was=switch_was, shell_was=shell_was)
    said = []
    assert _on(world, said, env) == codes.REFUSED
    assert world.switched == [SET] and world.tunnel.acts == []
    assert world.unset == ([] if switch_was else [UNSET])
    assert world.stopped == (0 if shell_was else 1)
    assert ("ui: gateway.enabled unset again (by moxi ui gateway enable)" in said) != switch_was


def test_on_stopped_at_the_question_puts_back_what_it_turned_on_and_stops(env, monkeypatch):
    world = World(monkeypatch, env, answer=KeyboardInterrupt(), shell_was=True)
    with pytest.raises(KeyboardInterrupt):
        _on(world, env=env)
    assert world.asked == [verbs.ADD_QUESTION] and world.tunnel.acts == []
    assert world.unset == [UNSET] and world.stopped == 0


def test_on_with_a_tunnel_refusal_before_its_question_leaves_the_switch_as_before(
        env, monkeypatch):
    # Only an act that asked and got no yes it could act on is put back.
    refused = _tunnel_errors().Refused("port 8461 is taken", None)
    world = World(monkeypatch, env, tunnel=Tunnel(fails=refused))
    assert _on(world, env=env) == codes.REFUSED
    assert world.asked == [] and world.unset == [] and world.stopped == 0


def test_a_plan_that_changed_under_tunnels_lock_is_refused_and_never_asked_twice(
        env, monkeypatch):
    world = World(monkeypatch, env, tunnel=Tunnel(replan=True))
    with pytest.raises(cli.Refused, match="run `moxi ui gateway enable` again") as no:
        _on(world, env=env)
    assert no.value.code == codes.TEMPFAIL
    assert world.asked == [verbs.ADD_QUESTION] and world.tunnel.acts == []
    # The yes went to another plan, so nothing tunnel did was asked for: put back.
    assert world.unset == [UNSET] and world.stopped == 1
    world = World(monkeypatch, env, address=Address(), tunnel=Tunnel(replan=True))
    with pytest.raises(cli.Refused, match="run `moxi ui gateway disable` again") as no:
        verbs.cmd_disable(_ns(), print)
    assert no.value.code == codes.TEMPFAIL
    assert world.asked == [f"{verbs.OFF_QUESTION} {verbs.OFF_PERSIST}"]
    assert world.tunnel.acts == []


@pytest.mark.parametrize("code", [0, codes.REFUSED, codes.TEMPFAIL])
def test_on_from_another_run_adds_through_the_child_and_keeps_its_exit_code(
        env, monkeypatch, code):
    # The core lets the set pass, so the run reaches the entry; tunnel's child decides.
    world = World(monkeypatch, env, person=False, exits={"config": 0, "tunnel": code})
    said = []
    assert _on(world, said, env) == code
    assert world.words() == [SET_CHILD, ADD_CHILD]
    assert world.tunnel.acts == [] and world.asked == [] and world.person_tests == 1
    # A refusal is followed by the whole command for the person; other codes add nothing.
    assert (verbs.ADD_PERSON in said) == (code == codes.REFUSED)
    assert verbs.ADD_PERSON.endswith(": moxi ui gateway enable")


def _errors():
    api = _tunnel_errors()
    return [(api.ApplyError("tailscale serve failed: access denied", "moxi tunnel repair"),
             1, "tailscale serve failed: access denied", "moxi tunnel repair"),
            (api.Refused("port 8461 is taken", None), codes.REFUSED, "port 8461 is taken",
             None)]


@pytest.mark.parametrize("which", [0, 1])
def test_a_tunnel_error_for_the_person_is_said_as_tunnel_says_it(
        env, monkeypatch, capsys, which):
    error, code, reason, fix = _errors()[which]
    world = World(monkeypatch, env, tunnel=Tunnel(fails=error))
    assert _on(world, env=env) == code
    wanted = [f"moxi tunnel add: {reason}"] + ([f"  fix: {fix}"] if fix else [])
    assert capsys.readouterr().err.splitlines() == wanted
    world = World(monkeypatch, env, address=Address(), tunnel=Tunnel(fails=error))
    assert verbs.cmd_disable(_ns(), print) == code
    wanted[0] = f"moxi tunnel remove: {reason}"
    assert capsys.readouterr().err.splitlines() == wanted
    assert world.words() == [UNSET_CHILD]


def test_a_lock_held_past_the_wait_is_said_with_tunnels_fix(env, monkeypatch, capsys):
    held = verbs.files.LockTimeout(Path("tunnel.lock"), 4242)
    world = World(monkeypatch, env, tunnel=Tunnel(fails=held))
    assert _on(world, env=env) == codes.TEMPFAIL
    err = capsys.readouterr().err.splitlines()
    assert err == [f"moxi tunnel add: {held}", "  fix: try again once it is done"]


def test_any_other_error_in_tunnel_is_not_taken_for_its_own(env, monkeypatch):
    world = World(monkeypatch, env, tunnel=Tunnel(fails=KeyError("entries")))
    with pytest.raises(KeyError):
        _on(world, env=env)


class Unexpected(Exception):
    """An error tunnel's own code could raise that is none of its family."""


Unexpected.__module__ = "moxi_tunnel.acts"


def test_tunnels_errors_are_told_by_their_family_wherever_the_class_lives(
        env, monkeypatch, capsys):
    class Derived(_tunnel_errors().ApplyError):
        """A tunnel error whose class lives outside tunnel's package."""

    world = World(monkeypatch, env, tunnel=Tunnel(fails=Derived("serve failed", "moxi tunnel "
                                                                                "repair")))
    assert _on(world, env=env) == 1
    assert capsys.readouterr().err.splitlines() == ["moxi tunnel add: serve failed",
                                                    "  fix: moxi tunnel repair"]
    world = World(monkeypatch, env, tunnel=Tunnel(fails=Unexpected("entries")))
    with pytest.raises(Unexpected):
        _on(world, env=env)


def test_off_clears_the_switch_and_asks_nothing_with_no_entry(env, monkeypatch):
    # Turning off is open to every run.
    world = World(monkeypatch, env, person=False)
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == 0
    assert world.words() == [UNSET_CHILD]
    assert world.asked == [] and world.person_tests == 1


def test_off_for_the_person_removes_the_entry_here_with_one_question(env, monkeypatch):
    world = World(monkeypatch, env, address=Address())
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == 0
    # One question, after tunnel's lines, and it says what OFF_PERSIST tells.
    assert world.asked == [f"{verbs.OFF_QUESTION} {verbs.OFF_PERSIST}"]
    assert said[-3:-1] == Tunnel.LINES
    assert said[-1] == verbs.REMOVED
    assert world.tunnel.acts == [("remove", "ui", "gateway")]
    assert world.words() == [UNSET_CHILD] and world.person_tests == 1


def test_off_for_the_person_says_what_tunnel_removed_not_its_own_earlier_read(
        env, monkeypatch):
    # The earlier read gave another URL than the plan tunnel confirmed under its lock.
    lines = ["ui/gateway: remove https://gw.example.com/", "Paired devices lose this address.",
             "Its switch from Tailscale has not finished: its old Tailscale entry "
             "https://box.example.ts.net:8461/ is removed too."]
    world = World(monkeypatch, env, address=Address(port=8470), tunnel=Tunnel(lines=lines))
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == 0
    assert said[-4:] == [*lines, verbs.REMOVED]
    assert not any("8470" in line for line in said)


def test_off_for_the_person_and_a_no_keeps_the_entry_in_the_same_words(
        env, monkeypatch, capsys):
    world = World(monkeypatch, env, address=Address(form="unix"), kind="unix", answer=False)
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == 0
    assert world.asked == [verbs.OFF_QUESTION]
    assert said[-1] == verbs.OFF_KEPT and world.tunnel.acts == []
    assert world.words() == [UNSET_CHILD] and capsys.readouterr().err == ""


@pytest.mark.parametrize("code", [0, codes.REFUSED, codes.TEMPFAIL])
def test_off_from_another_run_removes_through_the_child_and_keeps_its_exit_code(
        env, monkeypatch, code):
    # A run that isn't the person's asks nothing here, terminal or none: the child decides.
    world = World(monkeypatch, env, address=Address(), person=False, answer=False,
                  exits={"config": 0, "tunnel": code})
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == code
    assert world.asked == [] and world.words() == [UNSET_CHILD, REMOVE_CHILD]
    assert world.tunnel.acts == [] and verbs.OFF_KEPT not in said
    # A refusal is followed by the whole command for the person; other codes add nothing.
    assert (verbs.REMOVE_PERSON in said) == (code == codes.REFUSED)
    assert verbs.REMOVE_PERSON.endswith(": moxi tunnel remove ui/gateway")


def test_off_with_a_record_that_cant_be_read_names_the_command(env, monkeypatch):
    world = World(monkeypatch, env, address=REFUSED)
    monkeypatch.setattr("moxi_ui.gateway.listener.read_tunnel",
                        lambda: SimpleNamespace(address=REFUSED, reason="applied.json is newer"))
    said = []
    assert verbs.cmd_disable(_ns(), said.append) == 0
    assert world.asked == [] and "applied.json is newer" in said[-1]
    assert "moxi doctor tunnel" in said[-1]
    assert said[-1].endswith("To remove it: moxi tunnel remove ui/gateway")
    assert world.words() == [UNSET_CHILD] and world.tunnel.acts == []


def test_the_person_beside_a_tunnel_without_interface_two_keeps_the_childs_road(
        env, monkeypatch):
    old = Tunnel()
    world = World(monkeypatch, env, address=Address())
    monkeypatch.setattr(verbs, "_tunnel_api", TUNNEL_API)
    monkeypatch.setattr(modules, "load", lambda name, *, interface=None: SimpleNamespace(
        state=modules.PRESENT if interface == 1 else modules.ABSENT,
        api=old if interface == 1 else None, reason="interface 2 is missing"))
    assert verbs.cmd_disable(_ns(), print) == 0
    assert world.asked == [f"{verbs.OFF_QUESTION} {verbs.OFF_PERSIST}"]
    assert world.words() == [UNSET_CHILD, REMOVE_CHILD] and old.acts == []


def test_with_no_tunnel_to_load_the_person_goes_through_the_child(env, monkeypatch):
    world = World(monkeypatch, env)
    monkeypatch.setattr(verbs, "_tunnel_api", lambda: None)
    assert _on(world, env=env) == 0
    assert world.words() == [ADD_CHILD]
    world = World(monkeypatch, env, address=Address())
    monkeypatch.setattr(verbs, "_tunnel_api", lambda: None)
    assert verbs.cmd_disable(_ns(), print) == 0
    assert world.words() == [UNSET_CHILD, REMOVE_CHILD]


# --- the doctor's rows --------------------------------------------------------------------------


def _facts(tmp_path, **kw) -> Facts:
    base = dict(system="linux", kind="tcp", runtime_dir=str(tmp_path / "r"),
                state_dir=str(tmp_path / "s"), switch=True, port=8460, gateway_port=8461,
                extra=True, extra_listed=True, tunnel="current", address=Address(), shell_running=True,
                acts={"acts": False, "reason": "tcp"}, hold=8461)
    base.update(kw)
    return Facts(**base)


@pytest.mark.parametrize(("listed", "needs"), [(True, None), (False, "ui[gateway]")])
def test_the_off_rows_need_the_gateway_extra_only_while_it_is_not_installed(
        tmp_path, listed, needs):
    facts = _facts(tmp_path, switch=False, address=None, extra=listed, extra_listed=listed)
    found = [doctor.gateway_row(facts), doctor.login_row(facts), doctor.audit_row(facts)]
    assert [(r.name, r.state, r.needs) for r in found] == [
        ("gateway", "off", needs), ("gateway login", "off", needs),
        ("gateway audit", "off", needs)]
    # The words are the same either way: only the mark tells an offer from a switch.
    other = _facts(tmp_path, switch=False, address=None, extra_listed=not listed)
    assert [r.detail for r in found] == [doctor.gateway_row(other).detail,
                                         doctor.login_row(other).detail,
                                         doctor.audit_row(other).detail]


def test_the_gateway_extra_is_listed_by_the_listings_own_test(monkeypatch):
    from moxi import cli

    asked = []

    def extra_installed(dist, extra):
        asked.append((dist, extra))
        return extra == "gateway" and installed

    monkeypatch.setattr(cli, "extra_installed", extra_installed)
    for installed in (True, False):
        assert doctor.gateway_extra_listed() is installed
    assert asked == [("moxi-ui", "gateway")] * 2


def test_the_gateway_row_is_off_then_ok_with_what_it_serves(tmp_path):
    row = doctor.gateway_row(_facts(tmp_path, switch=False, address=None))
    assert row.state == "off"
    row = doctor.gateway_row(_facts(tmp_path))
    assert row.state == "ok"
    assert "https://box.example.ts.net:8461/" in row.detail and "127.0.0.1:8461" in row.detail
    assert "0 devices" in row.detail and doctor.ACTS_LINES["tcp"] in row.detail
    row = doctor.gateway_row(_facts(tmp_path, kind="unix", acts={"acts": True, "reason": None}))
    assert row.detail.endswith("the phone's acts on")
    row = doctor.gateway_row(_facts(tmp_path, shell_running=False, acts=None))
    assert row.state == "ok" and row.detail.endswith("off: Moxi isn't running")


@pytest.mark.parametrize(("change", "detail", "problem", "command"), [
    ({"moved": "MOXI_HOME moves the shell's runtime directory"}, "MOXI_HOME",
     "Your terminal and the browser service look for the gateway's files in different folders", None),
    ({"extra": False}, "extra isn't installed", "The phone gateway is on, but its extra is missing",
     "moxi install ui --with gateway"),
    ({"tunnel": "absent", "address": None}, "tunnel isn't installed",
     "The phone gateway is on, but the tunnel it needs is missing",
     "moxi install ui --with tunnel"),
    ({"tunnel": "old", "tunnel_reason": "offers interfaces {1}"}, "too old for the gateway",
     "The installed tunnel does not provide the support this gateway needs", "uv tool upgrade moxi"),
    ({"gateway_port": 8460, "hold": None}, "the shell's own port",
     "The phone gateway and browser shell are set to use the same port", None),
    ({"kind": "unix", "path_problem": "the gateway's socket can't live under /x"}, "/x",
     "The phone gateway cannot use its socket path", None),
    ({"held": {"reason": "taken"}, "hold": None},
     "port 8461 was held by another program; the tunnel entry was removed",
     "Another program was using the phone gateway's port", None),
    ({"held": {"reason": "taken", "removed": None}, "hold": None},
     "port 8461 was held by another program; there was no tunnel entry to remove",
     "Another program was using the phone gateway's port", None),
    ({"kind": "unix", "held": {"reason": "taken"}}, "the gateway couldn't hold its socket",
     "The phone gateway could not listen on its socket", "moxi ui gateway enable"),
    ({"address": None}, "no ui/gateway tunnel entry",
     "The phone gateway is on, but the tunnel has no entry for it", "moxi ui gateway enable"),
    ({"address": None, "retired_problem": "/s/retired.json can't be read (not a list)"},
     "retired origins, /s/retired.json can't be read (not a list), so tunnel refuses",
     "The gateway's list of old addresses is unreadable, so it cannot add a new one", None),
    ({"address": Address(state="applying")}, "entry is applying",
     "The tunnel entry for the phone gateway is not active", "moxi tunnel repair"),
    ({"kind": "unix", "acts": {"acts": False, "reason": "target"}},
     "doesn't forward to this Moxi",
     "Phone controls are off because the tunnel forwards to the wrong place", "moxi tunnel repair"),
    ({"kind": "unix", "acts": {"acts": False, "reason": "persist"}},
     "the tunnel entry outlives Moxi",
     "Phone controls are off because the tunnel entry stays up when Moxi stops", "moxi tunnel repair"),
    ({"uid_found": False}, "can't tell which user tailscaled runs as",
     "Moxi could not identify the account that runs Tailscale", None),
    ({"uid_found": False, "system": "wsl"}, "outside this VM",
     "Moxi could not identify the account that runs Tailscale", None),
    ({"acts": {"acts": False, "reason": "tcp", "uid_found": False}},
     "the running Moxi hasn't yet found which user tailscaled runs as",
     "Phone access is blocked while Moxi looks for the account that runs Tailscale", None),
])
def test_each_failure_is_named_with_its_fix(tmp_path, monkeypatch, change, detail,
                                           problem, command):
    monkeypatch.setattr(doctor.sys, "prefix", str(tmp_path))
    (tmp_path / "uv-receipt.toml").write_text("[tool]\n")
    row = doctor.gateway_row(_facts(tmp_path, **change))
    assert row.state == "fail", row
    assert detail in row.detail
    assert (row.problem, row.fix_command) == (problem, command)
    if command:
        assert row.fix == f"{row.fix_words}. Run: {command}"


@pytest.mark.parametrize(("python", "uv"), [
    (r"C:\Python\python.exe", "/bin/uv"),
    (r"C:\Program Files\Python\python.exe", None),
    ("/some folder/python", "/bin/uv"),
])
def test_the_tunnel_update_uses_the_python_path_as_one_word(tmp_path, monkeypatch, python, uv):
    import shutil

    import moxi.paths

    monkeypatch.setattr(doctor.sys, "prefix", str(tmp_path))
    monkeypatch.setattr(shutil, "which", lambda name: uv)
    monkeypatch.setattr(moxi.paths, "python", lambda: python)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    [wanted] = project["optional-dependencies"]["tunnel"]
    words = (["uv", "pip", "install", "--python", python, wanted]
             if uv else [python, "-P", "-m", "pip", "install", wanted])
    row = doctor.gateway_row(_facts(tmp_path, tunnel="old"))
    assert row.problem == "The installed tunnel does not provide the support this gateway needs"
    assert row.fix_command == doctor.raise_tunnel() == pasted_line(words)


@pytest.mark.parametrize(("change", "detail", "problem", "words", "command"), [
    ({"address": REFUSED, "tunnel_reason": "applied.json is newer"}, "applied.json is newer",
     "Phone controls are off because the tunnel's record could not be read",
     "Run the tunnel's checks to find out why its record cannot be read",
     "moxi doctor tunnel"),
    ({"switch": False}, "gateway.enabled is off while",
     "The phone gateway is off, but the tunnel still has an entry for it",
     "Remove the unused tunnel entry", "moxi tunnel remove ui/gateway"),
    ({"address": Address(exposure="internet")}, "from the internet",
     "The phone gateway's address is reachable from the internet", None, None),
    ({"kind": "unix", "acts": {"acts": False, "reason": "origin"}}, "outlived Moxi",
     "Phone controls are off because this address once outlasted Moxi",
     "moxi tunnel remove ui/gateway, then moxi ui gateway enable", None),
    ({"kind": "unix", "acts": {"acts": False, "reason": "origin"},
      "address": Address(provider="cloudflare", port=443, exposure="own-devices")},
     "outlived Moxi", "Phone controls are off because this address once outlasted Moxi",
     "--hostname <new>", None),
    ({"acts": {"acts": False, "reason": "tether"}}, "the shell is tethering again",
     "Phone controls are off while the browser shell reconnects to the tunnel", None, None),
])
def test_each_warning_is_named_with_its_fix(tmp_path, change, detail, problem, words, command):
    row = doctor.gateway_row(_facts(tmp_path, **change))
    assert row.state == "warn", row
    assert detail in row.detail
    assert (row.problem, row.fix_command) == (problem, command)
    assert (row.fix is None) if words is None else (words in row.fix_words and words in row.fix)


def test_a_stale_device_is_a_warning(tmp_path):
    stale = SimpleNamespace(stale=True, name="old phone")
    row = doctor.gateway_row(_facts(tmp_path, devices=[stale]))
    assert row.state == "warn" and "old phone" in row.detail and "1 device," in row.detail
    assert (row.problem, row.fix_command) == (
        "Some paired devices need to pair again to use the phone gateway", None)
    assert "moxi ui gateway revoke <id>" in row.fix_words
    row = doctor.gateway_row(_facts(tmp_path, switch=False, devices=[stale]))
    assert (row.problem, row.fix_command) == (
        "The phone gateway is off, but the tunnel still has an entry for it",
        "moxi tunnel remove ui/gateway")
    assert "moxi ui gateway revoke <id>" in row.fix


def test_a_device_file_that_cant_be_read_is_a_warning_and_counts_no_devices(tmp_path):
    problem = f"{tmp_path}/s/gateway/devices.json can't be read (not JSON)"
    row = doctor.gateway_row(_facts(tmp_path, devices_problem=problem))
    assert row.state == "warn" and problem in row.detail and "0 devices" not in row.detail
    assert row.problem == "The phone gateway can't read its list of paired devices"
    assert row.fix_command is None


def test_the_facts_hold_the_device_files_problem(tmp_path, monkeypatch):
    state = Layout("ui").state_dir()
    _device(state, "phone")
    path = devices_path(state)
    path.write_bytes(path.read_bytes()[:-3])
    facts = doctor.read_facts()
    assert facts.devices == [] and "can't be read" in facts.devices_problem
    path.unlink()
    facts = doctor.read_facts()
    assert facts.devices == [] and facts.devices_problem is None


REFUSAL = "the act /api/go reaches the gateway but its status route /api/job doesn't"


def test_each_module_the_running_gateway_refuses_is_a_warning_naming_its_route(tmp_path):
    acts = {"acts": False, "reason": "tcp",
            "refusals": {"fixture": REFUSAL, "other": "the act /x reaches the gateway but "
                                                      "isn't a confirmed act"}}
    row = doctor.gateway_row(_facts(tmp_path, acts=acts))
    assert row.state == "warn" and row.fix is None
    assert (row.problem, row.fix_command) == (
        "The phone gateway leaves out a module whose controls it cannot offer safely", None)
    assert row.detail.startswith(f"fixture gets no gateway mount: {REFUSAL}; other gets no "
                                 "gateway mount: the act /x")
    assert row.detail.endswith(doctor.ACTS_LINES["tcp"]), "what it serves is still said"
    row = doctor.gateway_row(_facts(tmp_path, acts=acts, address=REFUSED,
                                    tunnel_reason="applied.json is newer"))
    assert row.detail.startswith("the tunnel's record can't be read")
    assert f"fixture gets no gateway mount: {REFUSAL}" in row.detail
    assert (row.problem, row.fix_command) == (
        "Phone controls are off because the tunnel's record could not be read",
        "moxi doctor tunnel")
    # A failure still comes first, and a stopped shell or a malformed list names nothing.
    row = doctor.gateway_row(_facts(tmp_path, acts=acts, extra=False))
    assert (row.state, row.problem, row.fix_command) == (
        "fail", "The phone gateway is on, but its extra is missing", "moxi install ui --with gateway")
    assert doctor.gateway_row(_facts(tmp_path, acts=acts, shell_running=False)).state == "ok"
    for bad in ([REFUSAL], {"no/name": REFUSAL}, {"fixture": 3}, "fixture"):
        row = doctor.gateway_row(_facts(tmp_path, acts={**acts, "refusals": bad}))
        assert row.state == "ok", bad


def test_the_login_row_follows_the_resolved_start_and_the_unit(tmp_path):
    unit = SimpleNamespace(state="active", enabled=True)
    assert doctor.login_row(_facts(tmp_path, switch=False)).state == "off"
    row = doctor.login_row(_facts(tmp_path, starts="login", unit=unit))
    assert (row.state, row.detail) == ("ok", "the shell starts at login")
    row = doctor.login_row(_facts(tmp_path, system="darwin", starts="login", unit=unit))
    assert row.detail.endswith("from the next login")
    row = doctor.login_row(_facts(tmp_path, starts="connection", unit=unit))
    first = "The phone gateway is on, but the browser shell is not set up to start at login"
    assert (row.state, row.problem, row.fix_command) == ("warn", first, "moxi install ui")
    row = doctor.login_row(_facts(tmp_path, starts="login",
                                  unit=SimpleNamespace(state="missing", enabled=None)))
    assert (row.state, row.problem, row.fix_command) == ("warn", first, "moxi install ui")
    row = doctor.login_row(_facts(tmp_path, system="win32", starts="connection", unit=unit))
    assert row.state == "ok" and "every logon" in row.detail
    row = doctor.login_row(_facts(tmp_path, system="win32", unit=None))
    unconfirmed = "Moxi could not confirm that the browser shell is set to start at login"
    assert (row.state, row.problem, row.fix_command) == ("warn", unconfirmed, "moxi install ui")
    row = doctor.login_row(_facts(tmp_path, starts=None, unit=unit))
    assert (row.state, row.problem, row.fix_command) == ("warn", unconfirmed, "moxi install ui")
    row = doctor.login_row(_facts(tmp_path, system="win32",
                                  unit=SimpleNamespace(state="inactive", enabled=False)))
    assert (row.state, row.problem, row.fix_command) == (
        "warn", "The phone gateway is on, but its Windows logon task will not start the shell",
        "moxi install ui")


@pytest.mark.skipif(os.name != "posix", reason="Windows keeps no mode bits, so its audit "
                    "row reads none")
def test_the_audit_row_checks_modes(tmp_path):
    facts = _facts(tmp_path, switch=False, state_dir=str(tmp_path / "phone state"))
    assert doctor.audit_row(facts).state == "off"
    audit = Audit(facts.state_dir)
    audit("held", {"reason": "x"})
    audit.close()
    assert doctor.audit_row(facts).state == "ok"
    day = next((Path(facts.state_dir) / "gateway" / "audit").glob("*.jsonl"))
    day.chmod(0o644)
    row = doctor.audit_row(facts)
    assert row.state == "fail" and "644" in row.detail
    problem = "The phone gateway's audit log has permissions that allow other accounts in"
    assert (row.problem, row.fix_command) == (problem, pasted_line(["chmod", "600", str(day)]))
    day.chmod(0o600)
    day.parent.chmod(0o755)
    row = doctor.audit_row(facts)
    assert (row.state, row.problem, row.fix_command) == (
        "fail", problem, pasted_line(["chmod", "700", str(day.parent)]))
    row = doctor.audit_row(facts, uid=os.getuid() + 1)
    assert (row.state, row.problem, row.fix_command) == (
        "fail", "Part of the phone gateway's audit log belongs to another account", None)


def test_the_doctor_reads_a_current_hold_failure_from_the_audit_log(monkeypatch):
    monkeypatch.setattr(doctor, "_shell", lambda: (True, 0.0))
    monkeypatch.setattr(doctor, "tunnel_state", lambda: ("absent", "tunnel isn't installed"))
    monkeypatch.setattr(endpoint, "resolve_kind", lambda name, passed=(): "tcp")
    state = Layout("ui").state_dir()
    audit = Audit(state)
    audit("held", {"reason": "port 8461 is held by another program"})
    audit.close()
    facts = doctor.read_facts()
    assert facts.held is not None and facts.held["kind"] == "held"
    monkeypatch.setattr(doctor, "_shell", lambda: (False, None))
    assert doctor.read_facts().held is None
    names = [row.name for row in doctor.rows()]
    assert names == ["gateway", "gateway login", "gateway audit"]


@pytest.mark.parametrize("text", [b"{}", b"not json", b"\xff"])
def test_the_doctor_names_a_copy_of_the_retired_origins_it_cant_read(monkeypatch, text):
    monkeypatch.setattr(doctor, "_shell", lambda: (False, None))
    monkeypatch.setattr(doctor, "tunnel_state", lambda: ("absent", "tunnel isn't installed"))
    state = Layout("ui").state_dir()
    assert doctor.read_facts().retired_problem is None
    path = decl.retired_path(state)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text)
    problem = doctor.read_facts().retired_problem
    assert problem is not None and problem.startswith(f"{path} can't be read (")


def test_the_command_that_raises_an_installed_tunnel(tmp_path):
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    [wanted] = project["optional-dependencies"]["tunnel"]
    assert wanted.startswith("moxi-tunnel>=")
    (tmp_path / "uv-receipt.toml").write_text("[tool]\n")
    assert doctor.raise_tunnel(str(tmp_path)) == "uv tool upgrade moxi"
    plain = tmp_path / "plain"
    plain.mkdir()
    text = doctor.raise_tunnel(str(plain), which=lambda name: "/bin/uv", python="/env/python")
    assert text == pasted_line(["uv", "pip", "install", "--python", "/env/python", wanted])
    text = doctor.raise_tunnel(str(plain), which=lambda name: None, python="/env/python")
    assert text == pasted_line(["/env/python", "-P", "-m", "pip", "install", wanted])


def test_the_installer_counts_any_installed_tunnel_as_the_extra():
    """Why `on` names its own command: the core counts an extra installed by its
    distributions alone, whatever their versions."""
    from moxi import cli as core_cli

    assert core_cli.extra_installed("moxi-ui", "tunnel")
    assert "Version ranges are not checked" in (core_cli.extra_installed.__doc__ or "")


# --- the announcement and the settings mark -----------------------------------------------------


def test_the_shell_starts_at_login_while_the_switch_is_on():
    from moxi import units

    found = modules.load("ui")
    assert found.state == modules.PRESENT, found.reason
    assert found.daemons["shell"]["socket"]["start"] == {"login": "gateway.enabled"}
    assert units.starts(found) == {"shell": "connection"}


def _listing(now):
    return {"daemons": {"shell": {"socket": {"setting": "port",
                                             "start": {"login": "gateway.enabled"}}}},
            "starts": {"shell": now}}


@pytest.mark.parametrize(("platform", "now", "mark"), [
    ("linux", "login", "starts the shell at login; the shell starts at login now"),
    ("linux", "connection", "starts the shell at login; the shell starts at the first "
                            "connection now"),
    ("darwin", "login", "starts the shell at login; the shell starts at login now, from the "
                        "next login"),
    ("linux", None, "starts the shell at login"),
    ("win32", "connection", "the shell starts at every logon on Windows; this switch doesn't "
                            "change that"),
])
def test_the_settings_mark_of_the_login_switch(platform, now, mark):
    item = {"name": "gateway.enabled", "type": "bool", "read": "use", "value": True}
    out = settings.descriptor("ui", item, switches=settings.switches_of(_listing(now)),
                              logins=settings.logins_of(_listing(now)), platform=platform)
    assert out["mark"] == mark
    assert "restart" not in out["mark"]
    other = settings.descriptor("ui", {"name": "theme.mode", "type": "enum", "read": "use"},
                                logins=settings.logins_of(_listing(now)), platform=platform)
    assert other["mark"] == settings.MARK_NOW
