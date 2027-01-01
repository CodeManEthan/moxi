"""When an agent's own server changes: the removal listener services calls before the
service goes, an add and a removal crossed at each step, an agent taking its own address
off, the orphan reads, repair, the uninstalls, and services missing or too old."""

from __future__ import annotations

import pytest

from fake_launcher import FakeLauncher
from fake_services import FakeServices
from fake_tailscale import HOST
from local_servers import serving
from moxi_tunnel import acts, cli, locks, record, removal, uninstall
from moxi_tunnel.errors import Refused

KEY = "services/web"


def run(capsys, *argv) -> tuple[int, str, str]:
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


class Stop(BaseException):
    """A stop between two steps, as a crash or an ended child leaves it."""


@pytest.fixture
def svc(services):
    fake = FakeServices()
    fake.add("web")
    services["api"] = fake
    return fake


@pytest.fixture
def server():
    with serving("any") as one:
        yield one


@pytest.fixture
def on(svc, tailscale, server, yes):
    """services/web with its address on."""
    acts.add(KEY, loopback_port=server.port, ask=yes)
    assert record.read().entries[KEY].state == "on"
    return server


def stop_at(monkeypatch, name: str) -> None:
    def step(at):
        if at == name:
            raise Stop(at)

    monkeypatch.setattr(acts, "_step", step)


def live(tailscale) -> dict:
    return tailscale.serve["Web"]


def other(person, launcher=None) -> None:
    person["answer"] = False
    if launcher is not None:
        launcher["api"] = FakeLauncher()


# -- the removal listener ------------------------------------------------------------------------

def test_the_listener_with_no_entry_does_nothing_and_reads_only_the_record(tailscale,
                                                                          monkeypatch):
    monkeypatch.setattr(locks, "held", lambda **kw: pytest.fail("took a lock"))
    removal.on_remove(KEY)
    assert tailscale.calls == [] and not record.record_path().exists()


def test_the_listener_takes_the_address_off(on, tailscale, capsys):
    removal.on_remove(KEY)
    assert KEY not in record.read().entries and live(tailscale) == {}
    assert f"tunnel: removed {KEY}" in capsys.readouterr().out
    removal.on_remove(KEY)  # a second call has nothing to do


def test_the_listener_takes_the_bare_name_too(on, tailscale):
    removal.on_remove("web")
    assert KEY not in record.read().entries


def test_the_listener_refuses_with_a_reason_and_a_fix_when_tailscale_cant_be_read(
        on, tailscale):
    tailscale.fail("serve-status", "tailscaled is not running\n")
    with pytest.raises(removal.Kept) as got:
        removal.on_remove(KEY)
    assert "can't be taken off, so the service stays" in got.value.reason
    assert got.value.fix.startswith(f"moxi tunnel remove {KEY}, then moxi services remove "
                                    "web again")
    tailscale.ok()
    assert record.read().entries[KEY].state == "on" and live(tailscale)


def test_the_listener_refuses_when_the_live_config_is_no_longer_moxis(on, tailscale):
    port = record.read().entries[KEY].port
    tailscale.foreign(port, "http://127.0.0.1:1")
    with pytest.raises(removal.Kept) as got:
        removal.on_remove(KEY)
    assert "no longer holds what Moxi applied" in got.value.reason
    assert f"tailscale serve --https={port} off" in got.value.fix
    assert KEY in record.read().entries


def test_the_listener_refuses_when_the_lock_stays_held(on, tailscale, monkeypatch):
    from moxi import files

    def busy(**kw):
        raise files.LockTimeout(locks.lock_path(), 4242)

    monkeypatch.setattr(locks, "held", busy)
    with pytest.raises(removal.Kept) as got:
        removal.on_remove(KEY)
    assert "held by process 4242" in got.value.reason


@pytest.mark.parametrize("where", ["read", "commit"])
def test_the_listener_names_the_record_when_it_cant_be_read_or_written(on, tailscale,
                                                                       monkeypatch, where):
    if where == "read":
        def broken(*args, **kw):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(record, "read", broken)
    else:
        def broken(*args, **kw):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(record, "commit", broken)
    with pytest.raises(removal.Kept) as got:
        removal.on_remove("web")
    path = str(record.record_path())
    assert path in got.value.reason and "can't be read or written" in got.value.reason
    assert got.value.fix.startswith(f"make {path} readable and writable by you")
    assert got.value.fix.endswith("then moxi services remove web again")


@pytest.mark.parametrize("stop", ["commit-removing", "after-the-removal"])
def test_a_call_ended_half_way_is_finished_at_the_next(on, tailscale, monkeypatch, stop):
    real = acts._Act.commit
    seen = []

    def commit(self, entries, **kw):
        seen.append(entries)
        if stop == "after-the-removal" and len(seen) == 2:
            raise Stop("ended before the entry was dropped")
        got = real(self, entries, **kw)
        if stop == "commit-removing":
            raise Stop("ended after the removing commit")
        return got

    monkeypatch.setattr(acts._Act, "commit", commit)
    with pytest.raises(Stop):
        removal.on_remove(KEY)
    monkeypatch.setattr(acts._Act, "commit", real)
    entry = record.read().entries[KEY]
    assert entry.state == "removing"
    assert bool(live(tailscale)) == (stop == "commit-removing")
    removal.on_remove(KEY)
    assert KEY not in record.read().entries and live(tailscale) == {}


# -- an add and a removal crossed ----------------------------------------------------------------

def test_a_removal_marked_before_the_add_leaves_nothing_to_add(svc, tailscale, server):
    svc.drop("web")
    with pytest.raises(Refused):
        acts.add(KEY, loopback_port=server.port, ask=pytest.fail)
    removal.on_remove(KEY)
    assert tailscale.changes() == [] and KEY not in record.read().entries


def test_a_removal_marked_between_the_question_and_the_locks_refuses_the_add(
        svc, tailscale, server):
    def ask(lines):
        svc.drop("web")
        return True

    with pytest.raises(Refused, match="services has no service web"):
        acts.add(KEY, loopback_port=server.port, ask=ask)
    assert tailscale.changes() == [] and KEY not in record.read().entries


@pytest.mark.parametrize("step", ["add-applying", "add-applied"])
def test_a_removal_after_an_add_stopped_at_each_step_takes_it_off(svc, tailscale, server,
                                                                  yes, monkeypatch, step):
    stop_at(monkeypatch, step)
    with pytest.raises(Stop):
        acts.add(KEY, loopback_port=server.port, ask=yes)
    monkeypatch.setattr(acts, "_step", lambda at: None)
    assert record.read().entries[KEY].state == "applying"
    svc.drop("web")
    removal.on_remove(KEY)
    assert KEY not in record.read().entries and live(tailscale) == {}


def test_a_removal_that_waits_on_the_add_finds_its_entry(svc, tailscale, server, yes,
                                                         monkeypatch):
    """The listener takes the locks the add holds: it runs once the add has let them go,
    and finds the entry the add wrote."""
    import threading

    threads = []
    done = threading.Event()

    def listen():
        removal.on_remove(KEY)
        done.set()

    def step(at):
        if at == "add-applied":
            threads.append(threading.Thread(target=listen))
            threads[0].start()

    monkeypatch.setattr(acts, "_step", step)
    acts.add(KEY, loopback_port=server.port, ask=yes)
    threads[0].join(30)
    assert done.is_set()
    assert KEY not in record.read().entries and live(tailscale) == {}


# -- an agent takes its own address off ----------------------------------------------------------

def test_an_agent_takes_its_own_servers_address_off_without_asking(on, tailscale, person,
                                                                   launcher, capsys):
    other(person, launcher)
    code, out, err = run(capsys, "remove", KEY)
    assert code == 0, err
    assert f"Take away the address of {KEY}?" in out
    assert launcher["api"].requests == {}
    assert KEY not in record.read().entries and live(tailscale) == {}


def test_an_agents_forget_of_its_own_address_still_asks(on, tailscale, person, launcher,
                                                        capsys):
    other(person, launcher)
    code, out, err = run(capsys, "remove", KEY, "--forget")
    assert code == 75 and launcher["api"].requests
    assert KEY in record.read().entries


def test_a_packages_address_still_asks_an_agent(alpha, tailscale, person, launcher, yes,
                                                capsys):
    acts.add("alpha/gateway", ask=yes)
    other(person, launcher)
    code, out, err = run(capsys, "remove", "alpha/gateway")
    assert code == 75 and "alpha/gateway" in record.read().entries


def test_the_person_is_asked_as_ever_for_an_own_server(on, tailscale, capsys, monkeypatch):
    import sys

    class Tty:
        def isatty(self):
            return True

        def readline(self):
            return "n\n"

    monkeypatch.setattr(sys, "stdin", Tty())
    code, out, err = run(capsys, "remove", KEY)
    assert code == 3 and "[y/N]" in out and KEY in record.read().entries


def test_an_agents_remove_that_fails_says_so(on, tailscale, person, capsys):
    other(person)
    tailscale.fail("off", "error: refused\n")
    code, out, err = run(capsys, "remove", KEY)
    assert code == 1 and "refused" in err
    assert KEY in record.read().entries


def test_an_agent_undoes_its_own_replace_that_has_not_settled_without_asking(
        svc, tailscale, server, person, launcher, yes, monkeypatch, capsys):
    tailscale.foreign(7443)
    stop_at(monkeypatch, "replace-applying")
    with pytest.raises(Stop):
        acts.add(KEY, loopback_port=server.port, port=7443, replace_=True, ask=yes)
    monkeypatch.setattr(acts, "_step", lambda at: None)
    assert record.read().entries[KEY].displaced
    other(person, launcher)
    code, out, err = run(capsys, "remove", KEY)
    assert code == 0, err
    assert launcher["api"].requests == {}
    assert KEY not in record.read().entries
    assert f"{HOST}:7443" in live(tailscale)  # the foreign config stays as it was


def test_an_agents_forget_of_a_replace_that_has_not_settled_still_asks(
        svc, tailscale, server, person, launcher, yes, monkeypatch, capsys):
    tailscale.foreign(7443)
    stop_at(monkeypatch, "replace-applying")
    with pytest.raises(Stop):
        acts.add(KEY, loopback_port=server.port, port=7443, replace_=True, ask=yes)
    monkeypatch.setattr(acts, "_step", lambda at: None)
    other(person, launcher)
    code, out, err = run(capsys, "remove", KEY, "--forget")
    assert code == 75 and launcher["api"].requests
    assert KEY in record.read().entries


# -- a yes binds the service it was asked for ------------------------------------------------------

def _added_again(svc) -> None:
    """The service taken away and added again under its name, and its address with it, on
    the same port: the same words, another service."""
    created = svc.add("web").created
    with locks.held(core=True):
        e = record.read().entries[KEY]
        record.commit({KEY: e.with_extra(service_created=created)})


def test_a_yes_for_repair_never_serves_a_later_service_of_the_name(on, tailscale, svc,
                                                                  person, launcher, capsys):
    tailscale.set_serve({})
    other(person, launcher)
    code, out, err = run(capsys, "repair")
    assert code == 75, err
    (request,) = launcher["api"].requests
    launcher["api"].answer(request, "allowed")
    _added_again(svc)
    code, out, err = run(capsys, "repair", "--request", request)
    assert code == 3 and "has changed since the person said yes" in err
    assert live(tailscale) == {}


def test_a_yes_for_forget_never_serves_a_later_service_of_the_name(on, tailscale, svc,
                                                                  person, launcher, capsys):
    other(person, launcher)
    code, out, err = run(capsys, "remove", KEY, "--forget")
    assert code == 75, err
    (request,) = launcher["api"].requests
    launcher["api"].answer(request, "allowed")
    _added_again(svc)
    code, out, err = run(capsys, "remove", KEY, "--forget", "--request", request)
    assert code == 3 and "has changed since the person said yes" in err
    assert KEY in record.read().entries


def test_the_same_service_keeps_its_yes_for_repair(on, tailscale, person, launcher, capsys):
    tailscale.set_serve({})
    other(person, launcher)
    run(capsys, "repair")
    (request,) = launcher["api"].requests
    launcher["api"].answer(request, "allowed")
    code, out, err = run(capsys, "repair", "--request", request)
    assert code == 0, err
    assert live(tailscale)


# -- orphan -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("what, said", [
    ("none", "services isn't installed"),
    ("too-old", "services can't say whether services/web is still the one you said yes "
                "to. Update it, or take the address off"),
    ("gone", "services has no service web"),
    ("again", "is another service than the one its address was made for"),
])
def test_an_entry_reads_orphan_for_each_reason(on, tailscale, services, svc, what, said):
    from moxi_tunnel import own

    if what == "none":
        services["api"], services["why"] = None, own.NOT_INSTALLED
    elif what == "too-old":
        services["api"], services["why"] = None, own.TOO_OLD
    elif what == "gone":
        svc.drop("web")
    else:
        svc.add("web")
    (state,) = acts.check("services", "web")
    assert state.check == "orphan" and said in state.detail
    assert state.fix == f"moxi tunnel remove {KEY}"


def test_an_entry_whose_services_cant_be_read_is_left_and_says_so(on, tailscale, svc):
    svc.fail("the store is busy", "try again")
    (state,) = acts.check("services", "web")
    assert state.check == "changed" and "not checked" in state.detail
    assert "the store is busy" in state.detail and state.fix == "try again"


def test_repair_leaves_an_orphan_and_remove_takes_it_off_without_services(
        on, tailscale, services, yes):
    services["api"] = None
    tailscale.set_serve({})
    before = len(tailscale.changes())
    got = acts.repair(ask=yes)
    assert got.code == 3 and any("orphan" in line for line in got.notes)
    assert len(tailscale.changes()) == before
    acts.remove(KEY, ask=yes)
    assert KEY not in record.read().entries


def test_an_add_refuses_an_orphan_until_it_is_removed(on, tailscale, svc, yes):
    svc.add("web")
    with pytest.raises(Refused, match="earlier service of that name"):
        acts.add(KEY, loopback_port=on.port, ask=pytest.fail)
    acts.remove(KEY, ask=yes)
    assert acts.add(KEY, loopback_port=on.port, ask=yes).address is not None


def test_the_doctor_shows_an_orphan_with_the_command(on, tailscale, svc):
    from moxi_tunnel import doctor

    svc.drop("web")
    (row,) = [r for r in doctor.rows() if r.name == KEY]
    assert row.state == "fail" and "orphan" in row.detail
    assert f"moxi tunnel remove {KEY}" in str(row.fix)


def test_the_doctor_warns_when_nothing_answers_for_an_own_server(on, tailscale, server):
    from moxi_tunnel import doctor

    server.close()
    (row,) = [r for r in doctor.rows() if r.name == f"{KEY} answers"]
    assert row.state == "warn" and f"{KEY} isn't running" in row.detail


# -- repair takes own entries up -------------------------------------------------------------------

def test_repair_puts_a_lost_address_of_an_own_server_back(on, tailscale, yes):
    tailscale.set_serve({})
    got = acts.repair(ask=yes)
    assert got.code == 0, got.notes
    assert f"{HOST}:{record.read().entries[KEY].port}" in live(tailscale)


def test_repair_finishes_a_half_add_of_an_own_server(svc, tailscale, server, yes,
                                                     monkeypatch):
    stop_at(monkeypatch, "add-applied")
    with pytest.raises(Stop):
        acts.add(KEY, loopback_port=server.port, ask=yes)
    monkeypatch.setattr(acts, "_step", lambda at: None)
    assert acts.repair(ask=yes).code == 0
    assert record.read().entries[KEY].state == "on"


# -- the uninstalls --------------------------------------------------------------------------------

def test_an_uninstall_of_services_past_its_teardown_takes_the_address_off(on, tailscale):
    uninstall.on_uninstall("services")
    assert KEY not in record.read().entries and live(tailscale) == {}


def test_tunnels_teardown_takes_an_own_servers_address_off(on, tailscale):
    uninstall.teardown()
    assert KEY not in record.read().entries and live(tailscale) == {}


# -- services missing or too old -------------------------------------------------------------------

def test_without_services_every_other_target_works(alpha, tailscale, yes):
    assert acts.add("alpha/gateway", ask=yes).address is not None
    assert acts.check("alpha", "gateway")[0].check == "ok"
    acts.remove("alpha/gateway", ask=yes)


def test_the_listener_is_declared_in_services_group():
    from importlib.metadata import distribution

    eps = [ep for ep in distribution("moxi-tunnel").entry_points
           if ep.group == "moxi.services.removals"]
    assert [(ep.name, ep.value) for ep in eps] == [("tunnel", "moxi_tunnel.removal")]
