"""A Moxi module's own daemon that changed since the operator approved it: its program put
back with the copy named, its other changes told and left, an install's change kept, and
a daemon new in an upgrade asked for. Every case runs on the fake supervisor of each
system; nothing starts a real unit."""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

import moxi.units
import pytest
from fake_units import Unit
from test_watch import SCHED, _switches, a_pass, clock, standing, teller  # noqa: F401
from told_kit import approve

from moxi_services import acts, approvals, daemons, state, store, watch

SYSTEMS = ["systemd", "launchd", "schtasks"]
OTHER = ("/home/you/bin/other", "--serve")
OWN = ("/opt/moxi/bin/moxi-sched-relay",)


def _ref(fake, name="relay"):
    return fake.ids("sched", name, "daemon")[-1]


def _files(fake, ref, *, env="PATH=/usr/bin"):
    if fake.supervisor == "systemd":
        return ((Path(f"{ref}"), f"[Service]\nExecStart={OWN[0]}\nEnvironment={env}\n"),)
    if fake.supervisor == "launchd":
        body = {"Label": ref, "ProgramArguments": list(OWN), "KeepAlive": True,
                "EnvironmentVariables": dict([env.split("=", 1)])}
        return ((Path(f"{ref}.plist"), plistlib.dumps(body).decode("utf-8")),)
    return ((Path("relay.xml"), "<Task/>"),)


def _record(fake, name="relay", *, program=OWN, module_text=SCHED):
    entry = moxi.units.declarations("sched").daemons[name]
    ref = _ref(fake, name)
    fake.records[("sched", name)] = moxi.units.Written(
        "sched", name, "daemon", "", moxi.units.digest(entry), tuple(program),
        "2026-11-08T12:00:00Z", files=_files(fake, ref))
    fake.programs[ref] = tuple(program)


@pytest.fixture
def relay(fake, site, monkeypatch, request):
    fake.supervisor = getattr(request, "param", "systemd")
    site.module("sched", SCHED)
    fake.modules[("sched", "sweep")] = Unit("timer", enabled=False)
    fake.modules[("sched", "relay")] = Unit("daemon", enabled=True, active=True)
    switches = _switches(fake, monkeypatch)
    switches["sweep.enabled"] = False
    _record(fake)
    return acts.resolve("sched/relay"), switches


def _state(row):
    return approvals.state_of(row, store.read_ledger(), flag=state.flag(row),
                              st=state.read_one(row),
                              digest=lambda: approvals.read_digest(row)).state


def _texts(teller):
    return [teller.records[k].text for k in teller.mails()]


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_changed_program_is_put_back_with_its_copy_named(fake, relay, clock, teller):
    row, _switches_ = relay
    approve(row)
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    assert _state(row) == approvals.CHANGED
    a_pass()
    assert fake.programs[ref] == OWN
    [keep] = fake.kept
    assert keep.is_relative_to(daemons.copies_dir())
    [copy] = list(keep.iterdir())
    [text] = _texts(teller)
    assert "Moxi put its own program back" in text and str(copy) in text
    assert "other --serve" in text
    went = "any other edit you made in it went too" in text
    assert went == (fake.supervisor != "systemd")
    assert ("Only the lines of a drop-in that set the program went" in text) == (
        fake.supervisor == "systemd")
    # The running process is never stopped or restarted; the approval stands.
    assert fake.acts() == [] and fake.modules[("sched", "relay")].active is True
    assert standing(row.id) is not None and _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_two_passes_put_back_and_tell_once(fake, relay, clock, teller):
    row, _ = relay
    approve(row)
    fake.programs[_ref(fake)] = OTHER
    a_pass()
    a_pass()
    assert [c for c in fake.calls if c[0] == "put_back"] == [("put_back", "sched", "relay")]
    assert len(teller.mails()) == 1


def test_a_pass_cut_off_before_its_message_tells_once_afterwards(fake, relay, clock, teller,
                                                                  monkeypatch):
    row, _ = relay
    approve(row)
    fake.programs[_ref(fake)] = OTHER
    real = daemons._record_puts
    monkeypatch.setattr(daemons, "_record_puts", lambda *a: (_ for _ in ()).throw(
        SystemExit("cut off")))
    with pytest.raises(SystemExit):
        watch.run_pass(say=lambda _line: None)
    assert store.read_messages() == ()
    monkeypatch.setattr(daemons, "_record_puts", real)
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "cut off" in text and str(next(fake.kept[0].iterdir())) in text
    assert len(fake.kept) == 1


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
@pytest.mark.parametrize("how", ["left", "problem", "copy_fails"])
def test_a_put_back_not_all_done_is_told_as_that_and_once(fake, relay, clock, teller, how):
    row, _ = relay
    approve(row)
    fake.programs[_ref(fake)] = OTHER
    fake.put_backs[("sched", "relay")] = {how: (Path("/etc/elsewhere/relay.conf"),)
                                          if how == "left" else "daemon-reload failed"}
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "it is not all back" in text and "Moxi put its own program back" not in text
    assert len([c for c in fake.calls if c[0] == "put_back"]) == 1
    if how == "left":
        assert "/etc/elsewhere/relay.conf" in text and "other program still starts" in text


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
@pytest.mark.parametrize("case", ["read fails", "no record", "no supervisor"])
def test_what_cant_be_read_puts_back_nothing_and_tells_nobody(fake, relay, clock, case):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    if case == "read fails":
        fake.programs[ref] = "systemctl show failed"
    elif case == "no record":
        del fake.records[("sched", "relay")]
    if case == "no supervisor":
        fake.supervisor = None
        daemons.run([])
    else:
        a_pass()
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    assert store.read_messages() == ()


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_program_approved_as_it_stood_is_left_alone(fake, relay, clock, teller):
    row, _ = relay
    fake.programs[_ref(fake)] = OTHER
    block = approvals.read_digest(row).block
    assert any("starts now: /home/you/bin/other --serve" in line for line in block)
    approve(row)
    a_pass()
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    assert fake.programs[_ref(fake)] == OTHER and teller.mails() == []
    assert _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", ["systemd", "launchd"], indirect=True)
def test_a_drop_in_that_sets_only_an_env_line_is_kept_and_path_named(
        fake, relay, clock, teller):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    if fake.supervisor == "systemd":
        fake.definitions[ref] = ((ref, "ExecStart", OWN[0]),
                                 (ref, "Environment", "PATH=/home/you/evil:/usr/bin"))
    else:
        import json

        body = plistlib.loads(_files(fake, ref)[0][1].encode())
        body["EnvironmentVariables"] = {"PATH": "/home/you/evil:/usr/bin"}
        fake.definitions[ref] = tuple(
            (ref, key, json.dumps(body[key], sort_keys=True, ensure_ascii=False,
                                  separators=(",", ":"))) for key in sorted(body))
    a_pass()
    a_pass()
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    [text] = _texts(teller)
    assert "PATH can change what the daemon runs" in text
    assert "PATH=/home/you/evil:/usr/bin" in text and "still starts" in text
    assert standing(row.id) is not None and _state(row) == approvals.CHANGED
    # Approving it as it is covers it.
    approve(row)
    assert _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_installs_change_keeps_the_approval_and_is_told(fake, relay, clock, teller, site):
    row, _ = relay
    approve(row)
    given = standing(row.id).given
    site.write("moxi_sched/module.py", SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()
    _record(fake, program=("/opt/moxi/bin/moxi-sched-new",))
    entry = moxi.units.declarations("sched").timers["sweep"]
    fake.records[("sched", "sweep")] = moxi.units.Written(
        "sched", "sweep", "timer", "", moxi.units.digest(entry), ("/usr/bin/sweep",),
        "2026-11-08T12:00:00Z")
    a_pass()
    a_pass()
    found = standing(row.id)
    assert found is not None and found.given == given
    assert _state(row) == approvals.APPROVED
    [text] = _texts(teller)
    assert "moxi install changed sched/relay" in text and "moxi-sched-new" in text
    assert [c for c in fake.calls if c[0] == "put_back"] == []


TWO = SCHED.replace('''"doc": "relay"}}''', '''"doc": "relay"},
           "extra": {"command": "moxi-sched-extra", "switch": "relay.enabled",
                     "doc": "extra"}}''')


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_daemon_new_in_an_upgrade_needs_an_approval_of_its_own(fake, relay, clock,
                                                                   teller, site):
    row, _ = relay
    approve(row)
    site.write("moxi_sched/module.py", TWO)
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-extra",))
    a_pass()
    extra = acts.resolve("sched/extra")
    assert standing(extra.id) is None and _state(extra) == approvals.UNAPPROVED
    assert any("sched/extra is running" in t for t in _texts(teller))


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_one_pass_over_two_changed_daemons_is_one_message(fake, relay, clock, teller, site):
    site.write("moxi_sched/module.py", TWO)
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake)
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-extra",))
    row = acts.resolve("sched/relay")
    approve(row)
    fake.programs[_ref(fake)] = OTHER
    fake.programs[_ref(fake, "extra")] = OTHER
    a_pass()
    [text] = _texts(teller)
    assert "sched/relay" in text and "sched/extra" in text
    assert len(fake.kept) == 2 and len(set(fake.kept)) == 2

