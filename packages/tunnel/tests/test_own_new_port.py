"""A new port for an agent's own server: the same address sent to another loopback port
after a new yes. The record says at every moment which config of Moxi's may be live, so an
add stopped between any two of its calls, one that failed, one that timed out and one with
Tailscale unreadable are each finished by repair or taken off by remove, the service's
removal and tunnel's uninstall."""

from __future__ import annotations

import pytest

from fake_launcher import FakeLauncher
from fake_services import FakeServices
from fake_tailscale import HOST
from local_servers import serving
from moxi_tunnel import acts, cli, record, removal, uninstall
from moxi_tunnel.errors import ApplyError, Refused

KEY = "services/web"


class Stop(BaseException):
    """A stop between two calls, as a crash leaves it."""


@pytest.fixture
def svc(services):
    fake = FakeServices()
    fake.add("web")
    services["api"] = fake
    return fake


@pytest.fixture
def two():
    """The server on its old port and on its new one."""
    with serving("any") as old, serving("any") as new:
        yield old.port, new.port


@pytest.fixture
def on(svc, tailscale, two, yes):
    """services/web on, to the old port; gives its outside port."""
    got = acts.add(KEY, loopback_port=two[0], ask=yes)
    return got.address.port


def handler(tailscale, outside: int) -> str | None:
    web = tailscale.serve["Web"].get(f"{HOST}:{outside}")
    return web["Handlers"]["/"]["Proxy"] if web else None


def entry():
    return record.read().entries.get(KEY)


def move(two, ask, monkeypatch=None, stop: str | None = None):
    if stop is not None:
        def step(at):
            if at == stop:
                raise Stop(at)

        monkeypatch.setattr(acts, "_step", step)
    try:
        return acts.add(KEY, loopback_port=two[1], ask=ask)
    finally:
        if monkeypatch is not None:
            monkeypatch.setattr(acts, "_step", lambda at: None)


# -- the new port ---------------------------------------------------------------------------------

def test_a_new_port_keeps_the_address_after_a_new_yes(on, tailscale, two, yes):
    got = move(two, yes)
    assert got.address.port == on and got.notes == [f"https://{HOST}:{on}/"]
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[1]}"
    e = entry()
    assert e.state == "on" and e.target == two[1] and e.next_target is None
    (lines,) = yes.asked[1:]
    assert lines[0] == (f"Send the address of {KEY} to another port? A yes keeps "
                        f"https://{HOST}:{on}/ and sends it to 127.0.0.1:{two[1]} in place "
                        f"of 127.0.0.1:{two[0]}.")
    assert lines[2] == f"Address: https://{HOST}:{on}/ (to 127.0.0.1:{two[1]} on this computer)"


def test_an_agent_asks_for_a_new_port_and_the_yes_is_the_persons(on, tailscale, two, person,
                                                                 launcher, capsys):
    person["answer"] = False
    launcher["api"] = fake = FakeLauncher()
    argv = ["add", KEY, "--loopback-port", str(two[1])]
    assert cli.main(argv) == 75
    assert entry().target == two[0] and handler(tailscale, on).endswith(f":{two[0]}")
    fake.answer("r1", "allowed")
    assert cli.main([*argv, "--request", "r1"]) == 0
    assert entry().target == two[1]


def test_the_new_port_is_checked_before_anyone_is_asked(on, tailscale, two):
    from local_servers import free_port

    with pytest.raises(Refused, match="nothing answers on 127.0.0.1"):
        acts.add(KEY, loopback_port=free_port(), ask=pytest.fail)
    assert entry().target == two[0]


def test_while_an_entry_holds_both_ports_no_other_target_takes_either(
        on, tailscale, two, svc, yes, monkeypatch, alpha, config_file):
    with pytest.raises(Stop):
        move(two, yes, monkeypatch, "new-port-applying")
    svc.add("api")
    for port in two:
        with pytest.raises(Refused, match="forwarded to by services/web"):
            acts.add("services/api", loopback_port=port, ask=pytest.fail)
    config_file("alpha", f"port = {two[0]}\n")
    with pytest.raises(Refused, match="also services/web's"):
        acts.add("alpha/gateway", ask=pytest.fail)


# -- stopped between each two calls ------------------------------------------------------------

STOPS = {
    # after the commit that holds both ports, before the apply: the old config is live
    "new-port-applying": "old",
    # after the apply, before it is read back: the new config is live
    "new-port-applied": "new",
    # after the read back, before the last commit: the new config is live
    "new-port-read": "new",
}


@pytest.fixture(params=sorted(STOPS))
def stopped(request, on, tailscale, two, yes, monkeypatch):
    """The add stopped at one point; gives what is live then, `old` or `new`."""
    with pytest.raises(Stop):
        move(two, yes, monkeypatch, request.param)
    e = entry()
    assert e.state == "applying" and e.target == two[0] and e.next_target == two[1]
    live = STOPS[request.param]
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[0 if live == 'old' else 1]}"
    return live


def test_a_stopped_new_port_reads_half_and_repair_finishes_toward_the_new_port(
        stopped, on, tailscale, two, yes):
    (state,) = acts.check("services", "web")
    assert state.check == "half"
    got = acts.repair(ask=yes)
    assert got.code == 0, got.notes
    assert any(f"to 127.0.0.1:{two[1]}" in line for line in yes.asked[-1])
    e = entry()
    assert e.state == "on" and e.target == two[1] and e.next_target is None
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[1]}"


def test_a_stopped_new_port_is_taken_off_by_remove(stopped, on, tailscale, yes):
    acts.remove(KEY, ask=yes)
    assert entry() is None and handler(tailscale, on) is None


def test_a_stopped_new_port_is_taken_off_by_the_services_removal(stopped, on, tailscale,
                                                                  svc):
    svc.drop("web")
    removal.on_remove(KEY)
    assert entry() is None and handler(tailscale, on) is None


def test_a_stopped_new_port_is_taken_off_by_tunnels_uninstall(stopped, on, tailscale):
    uninstall.teardown()
    assert entry() is None and handler(tailscale, on) is None


def test_a_stopped_new_port_is_taken_off_by_the_uninstall_of_services(stopped, on,
                                                                      tailscale):
    uninstall.on_uninstall("services")
    assert entry() is None and handler(tailscale, on) is None


def test_with_tailscale_unreadable_each_changes_nothing_and_says_so(stopped, on, tailscale,
                                                                   svc, yes):
    before = entry()
    tailscale.fail("serve-status", "tailscaled is not running\n")
    got = acts.repair(ask=yes)
    assert got.code == 3 and any("tailscale can't be read" in n for n in got.notes)
    with pytest.raises(Exception, match="tailscaled is not running"):
        acts.remove(KEY, ask=yes)
    with pytest.raises(removal.Kept, match="tailscale can't be read"):
        removal.on_remove(KEY)
    with pytest.raises(Exception, match="tailscale can't be read"):
        uninstall.teardown()
    after = entry()
    assert after.to_json() == before.to_json()
    tailscale.ok()
    assert acts.repair(ask=yes).code == 0 and entry().target == before.next_target


# -- failed and timed out ------------------------------------------------------------------------

def test_an_apply_tailscale_refused_with_the_old_config_still_there_goes_back_whole(
        on, tailscale, two, yes):
    tailscale.fail("apply", "error: no\n")
    with pytest.raises(ApplyError) as got:
        move(two, yes)
    assert got.value.fix is None
    e = entry()
    assert e.state == "on" and e.target == two[0] and e.next_target is None
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[0]}"


def test_an_apply_that_failed_after_its_change_keeps_both(on, tailscale, two, yes):
    tailscale.fail("apply", "error: half\n", after=True)
    with pytest.raises(ApplyError) as got:
        move(two, yes)
    assert got.value.fix == "moxi tunnel repair"
    e = entry()
    assert e.state == "applying" and e.next_target == two[1] and "half" in e.detail
    tailscale.ok()
    assert acts.repair(ask=yes).code == 0 and entry().target == two[1]


def test_an_apply_that_timed_out_keeps_both(on, tailscale, two, yes, monkeypatch):
    from moxi_tunnel import tailscale as ts_

    monkeypatch.setattr(ts_, "TIMEOUT", 1.0)
    tailscale.edit(lambda s: s.update(hang=["apply"]))
    with pytest.raises(ApplyError) as got:
        move(two, yes)
    assert "did not answer" in got.value.reason and got.value.fix == "moxi tunnel repair"
    e = entry()
    assert e.state == "applying" and e.target == two[0] and e.next_target == two[1]
    tailscale.edit(lambda s: s.update(hang=[]))
    acts.remove(KEY, ask=yes)
    assert entry() is None and handler(tailscale, on) is None


def test_an_apply_that_said_yes_and_a_read_that_doesnt_show_it_keeps_both(
        on, tailscale, two, yes, monkeypatch):
    from moxi_tunnel import tailscale as ts_

    monkeypatch.setattr(ts_.Tailscale, "apply", lambda self, entry: None)
    with pytest.raises(ApplyError) as got:
        move(two, yes)
    assert got.value.fix == "moxi tunnel repair"
    e = entry()
    assert e.state == "applying" and e.target == two[0] and e.next_target == two[1]
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[0]}"


# -- repair and the two ports ---------------------------------------------------------------------

@pytest.fixture
def alpha_on(alpha, tailscale, yes):
    """alpha/gateway recorded on its port setting's value."""
    acts.add("alpha/gateway", ask=yes)
    return record.read().entries["alpha/gateway"].target


def test_repair_keeps_both_ports_when_another_setting_moves_onto_the_new_one(
        alpha_on, on, tailscale, two, yes, monkeypatch, config_file):
    with pytest.raises(Stop):
        move(two, yes, monkeypatch, "new-port-applying")
    config_file("alpha", f"port = {two[1]}\n")
    got = acts.repair(ask=yes)
    assert got.code == 3, got.notes
    assert any(line.startswith(f"{KEY}: left as it is: it is moving to 127.0.0.1:{two[1]}")
               for line in got.notes)
    e = entry()
    assert e.state == "applying" and e.target == two[0] and e.next_target == two[1]
    assert handler(tailscale, on) == f"http://127.0.0.1:{two[0]}"


def test_repair_puts_no_other_target_on_the_old_port_of_a_move(
        alpha_on, on, tailscale, two, yes, monkeypatch, config_file):
    with pytest.raises(Stop):
        move(two, yes, monkeypatch, "new-port-applying")
    config_file("alpha", f"port = {two[0]}\n")
    got = acts.repair(ask=yes)
    assert got.code == 3, got.notes
    assert record.read().entries["alpha/gateway"].target == alpha_on
    e = entry()
    assert e.target == two[0] and e.next_target == two[1]
    states = {s.target: s.check for s in acts.check()}
    assert states["alpha/gateway"] == "clash"


def test_repair_keeps_an_entry_whose_destination_moved_after_the_yes(
        alpha_on, tailscale, yes, monkeypatch, config_file):
    from local_servers import free_port

    first, second = free_port(), free_port()
    config_file("alpha", f"port = {first}\n")
    real = acts._do_repair

    def moved_meanwhile(plan, act):
        config_file("alpha", f"port = {second}\n")
        return real(plan, act)

    monkeypatch.setattr(acts, "_do_repair", moved_meanwhile)
    got = acts.repair(ask=yes)
    assert got.code == 1, got.notes
    assert any(f"not http://127.0.0.1:{first} as was asked" in line for line in got.notes)
    assert any(f"moved from {alpha_on} to {first}" in line for line in yes.asked[-1])
    assert record.read().entries["alpha/gateway"].target == alpha_on


def test_the_record_keeps_next_target_for_an_older_tunnel(on, tailscale, two, yes,
                                                           monkeypatch):
    import json

    with pytest.raises(Stop):
        move(two, yes, monkeypatch, "new-port-applying")
    raw = json.loads(record.record_path().read_text())["entries"][KEY]
    assert raw["next_target"] == two[1] and raw["target"] == two[0]
    assert raw["service_created"]
