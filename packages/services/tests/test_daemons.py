"""A Moxi module's own daemon that changed since the operator approved it: its program put
back with the copy named, its other changes told and left, an install's change kept, and
a daemon new in an upgrade asked for. Every case runs on the fake supervisor of each
system; nothing starts a real unit."""

from __future__ import annotations

import json
import plistlib
import sys
from contextlib import contextmanager
from dataclasses import replace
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


def _record(fake, name="relay", *, program=OWN, module_text=SCHED,
            at="2026-11-08T12:00:00Z", files=None):
    entry = moxi.units.declarations("sched").daemons[name]
    ref = _ref(fake, name)
    fake.records[("sched", name)] = moxi.units.Written(
        "sched", name, "daemon", "", moxi.units.digest(entry), tuple(program),
        at, files=_files(fake, ref) if files is None else files)
    fake.programs[ref] = tuple(program)


def _plist_fields(ref, body):
    """A plist's definition as the core's launchd backend reads it."""
    return tuple((ref, key, moxi.units.plist_json(body[key])) for key in sorted(body))


def _systemd_fields(ref, **set_):
    """A loaded service's definition as `systemctl show` gives the core: untouched, as
    the manager shows a unit Moxi wrote with `Environment=PATH=/usr/bin`, with `set_`
    over it."""
    fields = {"ExecStart": f"{{ path={OWN[0]} ; argv[]={OWN[0]} ; flags= }}",
              "WorkingDirectory": f"!{daemons._manager_home()}",
              "Environment": "PATH=/usr/bin", "EnvironmentFiles": "",
              "PassEnvironment": "", "UnsetEnvironment": "", "NeedDaemonReload": "no"}
    fields.update(set_)
    return tuple((ref, name, value) for name, value in fields.items())


def _interleaved(monkeypatch, between):
    """Run `between` once, after a pass's first read of the rows and before it takes the
    core lock to act on one: its second taking of the lock, the first being for the
    put-backs a cut-off pass left."""
    real = acts.between_acts
    taken = [0]

    @contextmanager
    def lock(timeout_s):
        taken[0] += 1
        if taken[0] == 2:
            between()
        with real(timeout_s):
            yield

    monkeypatch.setattr(acts, "between_acts", lock)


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
    assert ("From these drop-ins only the lines that set the program went" in text) == (
        fake.supervisor == "systemd")
    # The running process is never stopped or restarted; the approval stands.
    assert fake.acts() == [] and fake.modules[("sched", "relay")].active is True
    assert standing(row.id) is not None and _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_two_passes_one_after_the_other_put_back_and_tell_once(fake, relay, clock, teller):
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
        assert str(Path("/etc/elsewhere/relay.conf")) in text
        assert "other program still starts" in text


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


def _upgrade(site, text):
    site.write("moxi_sched/module.py", text)
    sys.modules.pop("moxi_sched.module", None)
    import moxi.modules

    moxi.modules.reset()


def _held(approval):
    return approval.digest, approval.block, approval.units, approval.given


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_upgrade_that_adds_a_daemon_leaves_the_approval_as_it_was_given(
        fake, relay, clock, teller, site):
    row, _ = relay
    approve(row)
    before = _held(standing(row.id))
    _upgrade(site, TWO)
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-extra",))
    a_pass()
    a_pass()
    row = acts.resolve("sched/relay")
    extra = acts.resolve("sched/extra")
    # The approval stays as it was given: not moved to a switch that now holds extra.
    assert _held(standing(row.id)) == before
    assert _state(row) == approvals.CHANGED
    assert standing(extra.id) is None and _state(extra) == approvals.UNAPPROVED
    texts = _texts(teller)
    [added] = [t for t in texts if "moxi install added sched/extra" in t]
    assert "under the switch relay.enabled, which you approved" in added
    assert "for sched/relay. sched/relay and sched/extra run now" in added
    assert "sched/relay reads changed since approved" in added
    assert "that approval covers sched/relay and sched/extra" in added
    assert "Its code is" in added
    assert not any("your approval goes on" in t for t in texts)
    assert not any("that change is gone" in t for t in texts)
    assert any("sched/extra is running" in t for t in texts)
    assert store.read_ledger().waiting(row.id) is not None
    assert fake.acts() == [] and fake.modules[("sched", "extra")].active is True
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    approve(row)
    assert _state(row) == approvals.APPROVED and _state(extra) == approvals.APPROVED


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_upgrade_that_takes_a_daemon_away_keeps_the_approval(fake, relay, clock,
                                                                teller, site):
    _upgrade(site, TWO)
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-extra",))
    row = acts.resolve("sched/relay")
    approve(row)
    given = standing(row.id).given
    _upgrade(site, SCHED)
    row = acts.resolve("sched/relay")
    a_pass()
    a_pass()
    found = standing(row.id)
    assert found is not None and found.given == given
    assert found.digest == approvals.read_digest(row).value
    assert set(json.loads(found.units)) == {"sched/relay"}
    assert _state(row) == approvals.APPROVED
    [text] = _texts(teller)
    assert "moxi install changed sched/relay" in text


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_upgrade_that_changes_only_an_approved_daemon_keeps_the_approval(
        fake, relay, clock, teller, site):
    _upgrade(site, TWO)
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-extra",))
    row = acts.resolve("sched/relay")
    approve(row)
    given = standing(row.id).given
    _upgrade(site, TWO.replace("moxi-sched-extra", "moxi-sched-new"))
    _record(fake, "extra", program=("/opt/moxi/bin/moxi-sched-new",))
    row = acts.resolve("sched/relay")
    a_pass()
    a_pass()
    found = standing(row.id)
    assert found is not None and found.given == given
    assert found.digest == approvals.read_digest(row).value
    assert _state(row) == approvals.APPROVED
    assert _state(acts.resolve("sched/extra")) == approvals.APPROVED
    # Told once, under whichever row of the switch the pass reached first.
    [text] = _texts(teller)
    assert "moxi install changed sched/" in text and "moxi-sched-new" in text


def _record_timer(fake, name="sweep"):
    entry = moxi.units.declarations("sched").timers[name]
    fake.records[("sched", name)] = moxi.units.Written(
        "sched", name, "timer", "", moxi.units.digest(entry), ("/usr/bin/sweep",),
        "2026-11-08T12:00:00Z")


def _add_extra(fake, site, text=TWO, program=("/opt/moxi/bin/moxi-sched-extra",)):
    _upgrade(site, text)
    fake.modules[("sched", "extra")] = Unit("daemon", enabled=True, active=True)
    _record(fake, "extra", program=program)


def _added_message(teller):
    [text] = [t for t in _texts(teller) if "moxi install added sched/extra" in t]
    return text


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_upgrade_that_adds_a_daemon_and_changes_the_approved_one_says_both(
        fake, relay, clock, teller, site):
    row, _ = relay
    approve(row)
    before = _held(standing(row.id))
    _add_extra(fake, site, TWO.replace("moxi-sched-relay", "moxi-sched-new"))
    _record(fake, program=("/opt/moxi/bin/moxi-sched-new",))
    a_pass()
    a_pass()
    row = acts.resolve("sched/relay")
    assert _held(standing(row.id)) == before and _state(row) == approvals.CHANGED
    text = _added_message(teller)
    gained = text.index("moxi install added sched/extra")
    also = text.index("The same upgrade changed sched/relay too. Before:")
    assert gained < also < text.index("moxi-sched-relay") < text.index("It runs now:")
    assert not any("your approval goes on" in t for t in _texts(teller))


@pytest.mark.parametrize("relay", ["systemd", "launchd"], indirect=True)
def test_an_upgrade_that_adds_a_daemon_to_one_with_a_change_of_yours_says_both(
        fake, relay, clock, teller, site):
    row, _ = relay
    _record(fake, at=store.stamp(clock.at - 3600))
    ref = _ref(fake)
    if fake.supervisor == "systemd":
        fake.definitions[ref] = _systemd_fields(ref, Environment="PATH=/home/you/bin")
    else:
        body = plistlib.loads(_files(fake, ref)[0][1].encode())
        body["EnvironmentVariables"] = {"PATH": "/home/you/bin"}
        fake.definitions[ref] = _plist_fields(ref, body)
    approve(row)
    before = _held(standing(row.id))
    _add_extra(fake, site)
    a_pass()
    a_pass()
    row = acts.resolve("sched/relay")
    assert _held(standing(row.id)) == before and _state(row) == approvals.CHANGED
    text = _added_message(teller)
    gained = text.index("moxi install added sched/extra")
    own = text.index("sched/relay carries a change of your own, which stays:")
    assert gained < own < text.index("/home/you/bin") < text.index("It runs now:")
    assert not any("The change stays and" in t for t in _texts(teller))


TIMED = SCHED.replace('"switch": "sweep.enabled"', '"switch": "relay.enabled"')
SWEPT = SCHED.replace('''"doc": "relay"}}''', '''"doc": "relay"},
           "extra": {"command": "moxi-sched-extra", "switch": "sweep.enabled",
                     "doc": "extra"}}''')


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_upgrade_that_adds_a_daemon_names_the_timer_behind_the_switch(
        fake, relay, clock, teller, site):
    _row, switches = relay
    _upgrade(site, TIMED)
    switches["relay.enabled"] = True
    fake.modules[("sched", "sweep")] = Unit("timer", enabled=True)
    _record_timer(fake)
    row = acts.resolve("sched/relay")
    approve(row)
    sweep = acts.resolve("sched/sweep")
    held = {ident: _held(standing(ident)) for ident in ("sched/relay", "sched/sweep")}
    _add_extra(fake, site, TWO.replace('"switch": "sweep.enabled"',
                                       '"switch": "relay.enabled"'))
    a_pass()
    a_pass()
    row, sweep = acts.resolve("sched/relay"), acts.resolve("sched/sweep")
    assert {ident: _held(standing(ident)) for ident in held} == held
    assert _state(row) == approvals.CHANGED and _state(sweep) == approvals.CHANGED
    text = _added_message(teller)
    assert "for sched/relay and sched/sweep" in text
    assert "sched/sweep stays on, on its own schedule" in text
    assert fake.acts() == [] and fake.modules[("sched", "sweep")].enabled is True


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_timer_only_switch_that_gains_a_daemon_is_told(fake, relay, clock, teller,
                                                         site):
    _row, switches = relay
    switches["sweep.enabled"] = True
    fake.modules[("sched", "sweep")] = Unit("timer", enabled=True)
    _record_timer(fake)
    sweep = acts.resolve("sched/sweep")
    approve(sweep)
    before = _held(standing(sweep.id))
    _add_extra(fake, site, SWEPT)
    a_pass()
    a_pass()
    sweep = acts.resolve("sched/sweep")
    assert _held(standing(sweep.id)) == before and _state(sweep) == approvals.CHANGED
    text = _added_message(teller)
    assert "under the switch sweep.enabled" in text and "for sched/sweep." in text
    assert "sched/sweep stays on" in text and "Its code is" in text
    assert fake.acts() == [] and fake.modules[("sched", "sweep")].enabled is True


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_daemon_taken_away_and_brought_back_widens_no_approval(fake, relay, clock,
                                                                 teller, site):
    _add_extra(fake, site)
    row = acts.resolve("sched/relay")
    approve(row)
    _upgrade(site, SCHED)
    a_pass()
    moved = _held(standing(row.id))
    assert set(json.loads(moved[2])) == {"sched/relay"}
    # The removed daemon's own approval ended in the write that moved relay's on.
    assert standing("sched/extra") is None
    _add_extra(fake, site, TWO.replace("moxi-sched-extra", "moxi-sched-other"),
               program=("/opt/moxi/bin/moxi-sched-other",))
    a_pass()
    a_pass()
    row, extra = acts.resolve("sched/relay"), acts.resolve("sched/extra")
    assert _held(standing(row.id)) == moved
    assert _state(row) == approvals.CHANGED
    assert standing(extra.id) is None and _state(extra) == approvals.UNAPPROVED


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_approval_with_no_units_is_never_moved_on_and_told_once(fake, relay, clock,
                                                                   teller, site):
    row, _ = relay
    approve(row)
    store.write(lambda conn: conn.execute("UPDATE approvals SET units = NULL"))
    before = _held(standing(row.id))
    _upgrade(site, SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    _record(fake, program=("/opt/moxi/bin/moxi-sched-new",))
    a_pass()
    a_pass()
    row = acts.resolve("sched/relay")
    assert _held(standing(row.id)) == before and _state(row) == approvals.CHANGED
    [text] = _texts(teller)
    assert "given before Moxi kept what each approval covers" in text
    assert "Its code is" in text
    assert store.read_ledger().waiting(row.id) is not None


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



@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_a_second_pass_between_a_passs_read_and_its_act_puts_back_once(
        fake, relay, clock, monkeypatch):
    row, _ = relay
    approve(row)
    fake.programs[_ref(fake)] = OTHER
    _interleaved(monkeypatch, lambda: daemons.run([]))
    daemons.run([])
    assert [c for c in fake.calls if c[0] == "put_back"] == [("put_back", "sched", "relay")]
    assert len(store.read_messages()) == 1 and len(fake.kept) == 1


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_install_between_a_passs_read_and_its_act_leaves_nothing_to_put_back(
        fake, relay, clock, monkeypatch):
    row, _ = relay
    approve(row)
    fake.programs[_ref(fake)] = OTHER

    def install():
        # moxi install writes the module's own unit again, under the core lock.
        _record(fake, at=store.stamp(clock.at + 60))

    _interleaved(monkeypatch, install)
    daemons.run([])
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    assert store.read_messages() == () and _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", ["launchd", "schtasks"], indirect=True)
def test_a_put_back_of_a_plist_or_task_takes_its_other_edits_too(fake, relay, clock,
                                                                  teller):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    fake.definitions[ref] = ((ref, "xml", "<Task>edited</Task>"),)
    a_pass()
    assert fake.programs[ref] == OWN and ref not in fake.definitions


@pytest.mark.parametrize("relay", ["systemd"], indirect=True)
@pytest.mark.parametrize("which", ["unit file", "drop-in", "both"])
def test_a_systemd_put_back_says_what_went_by_the_files_it_wrote(fake, relay, clock,
                                                                 teller, which):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    unit_dir = Path.home() / ".config" / "systemd" / "user"
    service, dropin = unit_dir / ref, unit_dir / f"{ref}.d" / "override.conf"
    restored = {"unit file": (service,), "drop-in": (dropin,),
                "both": (service, dropin)}[which]
    fake.put_backs[("sched", "relay")] = {"restored": restored}
    a_pass()
    [text] = _texts(teller)
    whole = "written again whole as Moxi recorded them, so any other edit" in text
    lines = "From these drop-ins only the lines that set the program went" in text
    assert whole == (which != "drop-in") and lines == (which != "unit file")
    for path in restored:
        assert str(path) in text


@pytest.mark.parametrize("relay", ["systemd"], indirect=True)
@pytest.mark.parametrize("setting, value, named", [
    ("EnvironmentFiles", "/home/you/env (ignore_errors=no)", "EnvironmentFiles"),
    ("PassEnvironment", "LD_PRELOAD", "LD_PRELOAD"),
    ("UnsetEnvironment", "PYTHONPATH", "PYTHONPATH"),
    ("WorkingDirectory", "/home/you/elsewhere", "WorkingDirectory"),
    ("ExecStartPre", "{ path=/home/you/pre ; argv[]=/home/you/pre ; flags= }",
     "ExecStartPre"),
])
def test_another_systemd_setting_is_told_as_not_approved_and_named(
        fake, relay, clock, teller, setting, value, named):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    fake.definitions[ref] = _systemd_fields(ref, **{setting: value})
    a_pass()
    a_pass()
    assert [c for c in fake.calls if c[0] == "put_back"] == []
    [text] = _texts(teller)
    assert f"{named} can change what the daemon runs" in text and "still starts" in text
    assert standing(row.id) is not None and _state(row) == approvals.CHANGED


@pytest.mark.parametrize("relay", ["systemd", "launchd"], indirect=True)
def test_an_untouched_unit_as_its_supervisor_shows_it_is_no_change(fake, relay, clock,
                                                                    teller):
    row, _ = relay
    ref = _ref(fake)
    if fake.supervisor == "systemd":
        # As the core writes it: quoted, each % doubled, and shown as one % by systemd.
        files = ((Path(ref), f'[Service]\nExecStart={OWN[0]}\n'
                             'Environment="MOXI_HOME=/home/a%%b c"\n'),)
        _record(fake, files=files)
        fake.definitions[ref] = _systemd_fields(ref, Environment='"MOXI_HOME=/home/a%b c"')
    else:
        body = {"Label": ref, "ProgramArguments": list(OWN), "KeepAlive": True,
                "Sockets": {"Listeners": {"SockFamily": "IPv4"}}, "Blob": b"\x01\x02"}
        _record(fake, files=((Path(f"{ref}.plist"), plistlib.dumps(body).decode()),))
        fake.definitions[ref] = _plist_fields(ref, body)
    assert daemons.drift("sched", "relay") is None
    approve(row)
    a_pass()
    assert teller.mails() == [] and _state(row) == approvals.APPROVED


@pytest.mark.parametrize("relay", ["systemd"], indirect=True)
def test_a_drop_in_that_sets_the_program_and_path_is_one_message(fake, relay, clock,
                                                                 teller):
    row, _ = relay
    approve(row)
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    fake.definitions[ref] = _systemd_fields(ref, Environment="PATH=/home/you/evil:/usr/bin")
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "Moxi put its own program back" in text
    assert "PATH can change what the daemon runs" in text and "Its code is" in text
    assert fake.programs[ref] == OWN and _state(row) == approvals.CHANGED
    assert store.read_ledger().waiting(row.id) is not None


@pytest.mark.parametrize("relay", ["systemd", "launchd"], indirect=True)
def test_a_change_approved_as_it_stood_that_goes_is_told_as_not_approved(
        fake, relay, clock, teller):
    row, _ = relay
    # Written before the approval, and not since.
    _record(fake, at=store.stamp(clock.at - 3600))
    ref = _ref(fake)
    if fake.supervisor == "systemd":
        fake.definitions[ref] = _systemd_fields(ref, Environment="PATH=/home/you/bin")
    else:
        body = plistlib.loads(_files(fake, ref)[0][1].encode())
        body["EnvironmentVariables"] = {"PATH": "/home/you/bin"}
        fake.definitions[ref] = _plist_fields(ref, body)
    approve(row)
    assert _state(row) == approvals.APPROVED
    del fake.definitions[ref]
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "that change is gone, and it reads as Moxi wrote it" in text
    assert "Its code is" in text
    assert _state(row) == approvals.CHANGED
    assert store.read_ledger().waiting(row.id) is not None


@pytest.mark.parametrize("relay", SYSTEMS, indirect=True)
def test_an_install_that_writes_back_a_program_approved_as_it_stood_is_not_approved(
        fake, relay, clock, teller):
    row, _ = relay
    _record(fake, at=store.stamp(clock.at - 3600))
    ref = _ref(fake)
    fake.programs[ref] = OTHER
    approve(row)
    given = standing(row.id).given
    clock.advance(60)
    _record(fake, at=store.stamp(clock.at))
    a_pass()
    a_pass()
    # The approval held a change of the operator's own: it was for that version alone.
    [text] = _texts(teller)
    assert "moxi install changed sched/relay" in text
    assert "it doesn't go on" in text and "Its code is" in text
    found = standing(row.id)
    assert found is not None and found.given == given
    assert _state(row) == approvals.CHANGED
    assert store.read_ledger().waiting(row.id) is not None
    assert [c for c in fake.calls if c[0] == "put_back"] == []


# --- the page's Put it back ---------------------------------------------------------------

DROP_IN = Path("/home/you/.config/systemd/user/moxi-sched-relay.service.d/mine.conf")


def _own_line(fake, row, *, value="/home/you/bin", path=DROP_IN):
    """A drop-in of the operator's own that sets PATH, as the supervisor loads it and as
    the core's `differs` reads it."""
    ref = _ref(fake, row.name)
    fake.definitions[ref] = _systemd_fields(ref, Environment=f"PATH={value}")
    fake.differences[("sched", row.name)] = moxi.units.Difference(
        "sched", row.name, "systemd",
        files=(moxi.units.DiffFile(path, ("[Service]", f'Environment="PATH={value}"'),
                                   None),))


def _press(row, digest=None):
    value = digest if digest is not None else approvals.read_digest(row).value
    return acts.put_back(row.id, caller=approvals.PAGE_PERSON, digest=value)


def _keys(ident):
    return sorted(k for k in store.read_told() if k.startswith(f"{daemons.CHANGED_HEAD}{ident}:"))


def test_a_recorded_value_with_a_newline_or_tab_is_no_change(fake, relay, clock, teller):
    row, _ = relay
    ref = _ref(fake)
    text = f'[Service]\nExecStart={OWN[0]}\nEnvironment="PATH=/usr/bin"\nEnvironment="X=a\\nb\\tc"\n'
    _record(fake, files=((Path(ref), text),))
    fake.definitions[ref] = _systemd_fields(ref, Environment='PATH=/usr/bin "X=a\\nb\\tc"')
    assert daemons.drift("sched", "relay") is None


@pytest.mark.parametrize(("written", "loaded"), [
    (r"\x01", r"$'X=\001'"),
    ("`", r'"X=\`"'),
])
def test_a_recorded_environment_value_shown_with_an_escape_is_unchanged(
        fake, relay, written, loaded):
    ref = _ref(fake)
    _record(fake, files=((Path(ref), f'[Service]\nEnvironment="X={written}"\n'),))
    fake.definitions[ref] = _systemd_fields(ref, Environment=loaded)
    assert daemons.drift("sched", "relay") is None


def test_a_line_drift_doesnt_read_is_a_change_by_its_file(fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    approve(row)
    before = approvals.read_digest(row).value
    fake.differences[("sched", "relay")] = moxi.units.Difference(
        "sched", "relay", "systemd",
        files=(moxi.units.DiffFile(DROP_IN, ("[Service]", "MemoryMax=1G"), None),))
    found = daemons.drift("sched", "relay")
    assert found.files == ((str(DROP_IN), "+", "MemoryMax=1G"),)
    assert approvals.read_digest(row).value != before
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "MemoryMax=1G" in text and "is not approved" in text
    # A line drift reads itself (the program, the environment) is not counted twice.
    fake.differences[("sched", "relay")] = moxi.units.Difference(
        "sched", "relay", "systemd",
        files=(moxi.units.DiffFile(DROP_IN, ("[Service]", "Environment=PATH=/usr/bin"),
                                   None),))
    assert daemons.drift("sched", "relay") is None
    assert approvals.read_digest(row).value == before


def test_a_press_puts_it_back_and_the_row_reads_approved_with_no_message(
        fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    approve(row)
    _own_line(fake, row)
    a_pass()
    [told_of] = _texts(teller)
    assert "PATH=/home/you/bin" in told_of
    # The message names the button in place of undoing the change by hand.
    assert daemons.UNDO_BUTTON in " ".join(told_of.split())
    assert "undo the change by hand" not in told_of
    assert store.read_ledger().waiting(row.id) is not None and _keys(row.id)
    out = _press(row)
    assert out.ok, out.lines
    assert ("put_back_whole", "sched", "relay") in fake.calls
    [keep] = [k for k in fake.kept if daemons.is_whole(k)]
    assert keep.is_relative_to(daemons.copies_dir()) and (keep / DROP_IN.name).is_file()
    said = "\n".join(out.lines)
    assert str(DROP_IN) in said and str(keep / DROP_IN.name) in said
    assert daemons.AS_WRITTEN_HOLDS in said
    # Nothing approved, nothing sent: the approval that stood holds again.
    assert _state(row) == approvals.APPROVED
    assert store.read_ledger().waiting(row.id) is None and _keys(row.id) == []
    a_pass()
    assert len(_texts(teller)) == 1
    # The same change made again is told again.
    _own_line(fake, row)
    a_pass()
    assert len(_texts(teller)) == 2


def test_a_press_where_the_approval_held_the_change_leaves_it_to_approve(
        fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    # Written before the approval, and not since: no install changed it.
    _record(fake, at=store.stamp(clock.at - 3600))
    _own_line(fake, row)
    approve(row)
    given = standing(row.id)
    _own_line(fake, row, value="/home/you/other")
    a_pass()
    assert len(_texts(teller)) == 1
    out = _press(row)
    assert out.ok, out.lines
    said = "\n".join(out.lines)
    assert daemons.AS_WRITTEN_OTHER in said
    assert _state(row) == approvals.CHANGED
    assert standing(row.id).digest == given.digest
    # The watch sends nothing of it, as nothing differs.
    a_pass()
    a_pass()
    assert len(_texts(teller)) == 1, _texts(teller)[1:]


def test_a_core_without_differs_says_to_undo_the_change_by_hand(fake, relay, clock, teller):
    row, _ = relay
    approve(row)
    _own_line(fake, row)
    a_pass()
    [told_of] = _texts(teller)
    assert "undo the change by hand" in told_of and daemons.UNDO_BUTTON not in told_of


def test_a_row_whose_files_cant_be_read_reads_not_known(fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = standing(row.id)
    fake.differences[("sched", "relay")] = moxi.units.Difference(
        "sched", "relay", "systemd", problem="its unit file can't be read")
    found = approvals.state_of(row, store.read_ledger(), flag=state.flag(row),
                               st=state.read_one(row),
                               digest=lambda: approvals.read_digest(row))
    assert (found.state, found.reason) == (approvals.NOT_KNOWN, approvals.UNREAD)
    assert approvals.NOT_KNOWN in approvals.state_lines(found)[0]
    # The watch tells nothing of it, and moves no approval on.
    a_pass()
    a_pass()
    assert _texts(teller) == []
    assert standing(row.id) == given
    # An unreadable file doesn't hide a change to the loaded program.
    fake.programs[_ref(fake)] = OTHER
    assert _state(row) == approvals.CHANGED


def _broke(fake, at="2026-12-25T10:00:00Z"):
    fake.differences[("sched", "relay")] = moxi.units.Difference(
        "sched", "relay", "launchd",
        load_try=moxi.units.LoadTry(at=at, ok=False,
                                    answer="Bootstrap failed: 5: Input/output error"))


@pytest.mark.parametrize("relay", ["launchd"], indirect=True)
def test_a_restart_that_didnt_bring_it_back_is_on_the_row_and_told_once(
        fake, relay, clock, teller):
    from moxi_services import pagehandlers

    row, _ = relay
    fake.with_differs()
    approve(row)
    assert pagehandlers.restarted_value(row) is None
    fake.differences[("sched", "relay")] = moxi.units.Difference(
        "sched", "relay", "launchd", load_try=moxi.units.LoadTry(at="2026-12-25T09:00:00Z",
                                                                  ok=True, answer="loaded"))
    seen = pagehandlers.restarted_value(row)
    assert seen["ok"] is True and "loaded again" in seen["line"]
    # One that worked is only seen on the row.
    a_pass()
    assert _texts(teller) == []
    _broke(fake)
    seen = pagehandlers.restarted_value(row)
    assert seen == {"ok": False, "line": f"{daemons.RESTART_BROKE} Bootstrap failed: 5: "
                    "Input/output error"}
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "sched/relay" in text and daemons.RESTART_BROKE in text
    assert "Input/output error" in text and "Restart" in text
    # A later restart that fails again is told again.
    _broke(fake, at="2026-12-25T11:00:00Z")
    a_pass()
    assert len(_texts(teller)) == 2


def test_restarts_that_didnt_bring_daemons_back_are_one_message():
    tried = moxi.units.LoadTry(at="2026-12-25T10:00:00Z", ok=False, answer="no such file")
    subject, text = daemons.broke_text([("sched/relay", tried), ("sched/other", tried)])
    assert subject == "2 daemons didn't come back after a restart"
    assert "sched/relay and sched/other" in text and text.count(daemons.RESTART_BROKE) == 2


def test_a_press_is_refused_unless_the_row_is_as_drawn_and_the_persons(fake, relay, clock,
                                                                         teller):
    row, _ = relay
    approve(row)
    _own_line(fake, row)
    # A core with no `differs`: no put-back.
    assert _press(row).code == 3
    fake.with_differs()
    drawn = approvals.read_digest(row).value
    other = acts.put_back(row.id, caller=approvals.other(name="an agent"), digest=drawn)
    assert other.code == 3 and acts.PUT_BACK_PERSON_ONLY in other.lines
    _own_line(fake, row, value="/home/you/other")
    assert _press(row, drawn).code == 3
    assert not [c for c in fake.calls if c[0] == "put_back_whole"]
    # One that reads approved has nothing to put back.
    approve(row)
    assert _press(row).code == 3


def test_a_failed_press_leaves_the_request_and_the_keys(fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    approve(row)
    _own_line(fake, row)
    a_pass()
    keys, waiting = _keys(row.id), store.read_ledger().waiting(row.id)
    fake.put_backs[("sched", "relay")] = {"copy_fails": True}
    out = _press(row)
    assert out.code == 1 and "could not copy" in "\n".join(out.lines)
    assert _keys(row.id) == keys and store.read_ledger().waiting(row.id) == waiting


@pytest.mark.parametrize("cut", ["before_copy", "after_copy", "before_settle",
                                 "during_settle", "after_settle"])
def test_a_press_cut_off_is_settled_by_the_watch(
        fake, relay, clock, teller, monkeypatch, cut):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = standing(row.id)
    _own_line(fake, row)
    a_pass()
    waiting = store.read_ledger().waiting(row.id)
    write, settle, set_told = Path.write_text, daemons.settle_whole, store.set_told

    def interrupt():
        raise SystemExit("cut off")

    def after_copy(path, *args, **kwargs):
        write(path, *args, **kwargs)
        interrupt()

    def after_settle(*args, **kwargs):
        settle(*args, **kwargs)
        interrupt()

    def during_settle(conn, key, message):
        set_told(conn, key, message)
        interrupt()

    with monkeypatch.context() as patch:
        match cut:
            case "before_copy":
                patch.setattr(fake, "put_back", lambda *a, **k: interrupt())
            case "after_copy":
                patch.setattr(Path, "write_text", after_copy)
            case "before_settle":
                patch.setattr(daemons, "settle_whole", lambda *a, **k: interrupt())
            case "during_settle":
                patch.setattr(store, "set_told", during_settle)
            case "after_settle":
                patch.setattr(daemons, "settle_whole", after_settle)
        with pytest.raises(SystemExit, match="cut off"):
            _press(row)

    [keep] = daemons.copies_dir().glob("*/*/*-whole")
    copy = keep / DROP_IN.name
    restored = cut not in ("before_copy", "after_copy")
    assert copy.is_file() == (cut != "before_copy")
    if cut != "after_settle":
        assert store.read_ledger().waiting(row.id) == waiting
        assert daemons._key(keep) not in store.read_told()
    a_pass()
    a_pass()
    texts = _texts(teller)
    if cut == "after_settle":
        assert len(texts) == 1
    else:
        assert len(texts) == 2 and "was cut off before it finished" in texts[1]
        assert "starts a program" not in texts[1]
        if copy.is_file():
            assert str(copy) in texts[1]
        else:
            assert "No copies were kept" in texts[1] and str(keep) in texts[1]
    assert standing(row.id) == given
    if not restored:
        # The cut happened before the file changed, so its request still stands.
        assert _state(row) == approvals.CHANGED
        assert store.read_ledger().waiting(row.id) == waiting
        assert _press(row).ok
    assert _state(row) == approvals.APPROVED and _settled(row.id)
    _own_line(fake, row)
    a_pass()
    assert len(_texts(teller)) == len(texts) + 1
    assert _state(row) == approvals.CHANGED


def test_an_install_after_a_press_on_an_approved_change_is_told_not_approved(
        fake, relay, clock, teller, site):
    row, _ = relay
    fake.with_differs()
    _record(fake, at=store.stamp(clock.at - 3600))
    _own_line(fake, row)
    approve(row)
    _own_line(fake, row, value="/home/you/other")
    clock.advance(60)
    _record(fake, at=store.stamp(clock.at))
    out = _press(row)
    assert out.ok, out.lines
    assert daemons.AS_WRITTEN_GOES_ON not in "\n".join(out.lines)
    a_pass()
    a_pass()
    [*_, text] = _texts(teller)
    assert "moxi install changed sched/relay" in text and "it doesn't go on" in text
    assert _state(row) == approvals.CHANGED
    assert store.read_ledger().waiting(row.id) is not None


def test_a_press_after_an_install_says_when_the_approval_goes_on(
        fake, relay, clock, teller, site):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = standing(row.id)
    _upgrade(site, SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    clock.advance(60)
    _record(fake, program=("/opt/moxi/bin/moxi-sched-new",), at=store.stamp(clock.at))
    row = acts.resolve(row.id)
    _own_line(fake, row)

    out = _press(row)

    assert out.ok and daemons.AS_WRITTEN_GOES_ON in out.lines
    assert standing(row.id) == given and _state(row) == approvals.CHANGED
    assert store.read_messages() == ()
    a_pass()
    a_pass()
    [text] = _texts(teller)
    assert "moxi install changed sched/relay" in text
    assert standing(row.id).id == given.id and _state(row) == approvals.APPROVED


def test_a_press_with_an_environment_file_beside_leaves_it_and_approves_nothing(
        fake, relay, clock, teller, monkeypatch, tmp_path):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = standing(row.id)
    _own_line(fake, row)
    beside = tmp_path / "service.d" / "shared.conf"
    beside.parent.mkdir()
    beside.write_text('[Service]\nEnvironment="PATH=/shared/bin"\n')
    key = (row.module, row.name)
    fake.differences[key] = replace(fake.differences[key], beside=(beside,))
    real = fake.put_back

    def put_back(*args, **kwargs):
        out = real(*args, **kwargs)
        fake.differences[key] = replace(fake.differences[key], beside=(beside,))
        ref = _ref(fake)
        fake.definitions[ref] = _systemd_fields(ref, Environment="PATH=/shared/bin")
        return out

    monkeypatch.setattr(fake, "put_back", put_back)
    out = _press(row)
    said = "\n".join(out.lines)
    assert out.ok and str(beside) in said and "PATH=/shared/bin" in said
    assert not any(line.startswith("It is as Moxi wrote it") for line in out.lines)
    assert beside.read_text() == '[Service]\nEnvironment="PATH=/shared/bin"\n'
    assert standing(row.id) == given and _state(row) == approvals.CHANGED
    assert store.read_messages() == ()
    a_pass()
    [text] = _texts(teller)
    assert "PATH=/shared/bin" in text


def test_a_press_with_a_new_daemon_leaves_the_switchs_approval_as_given(
        fake, relay, clock, teller, site):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = standing(row.id)
    _add_extra(fake, site)
    row = acts.resolve(row.id)
    _own_line(fake, row)

    out = _press(row)

    assert out.ok and daemons.AS_WRITTEN_OTHER in out.lines
    assert standing(row.id) == given and _state(row) == approvals.CHANGED
    assert standing("sched/extra") is None and store.read_messages() == ()
    a_pass()
    a_pass()
    assert "does not go on" in _added_message(teller)
    assert standing(row.id) == given and standing("sched/extra") is None


EXTRA_DROP_IN = Path("/home/you/.config/systemd/user/moxi-sched-extra.service.d/mine.conf")


def _two(fake, site):
    """Daemons relay and extra under one switch, both as Moxi wrote them, approved."""
    _add_extra(fake, site)
    fake.with_differs()
    row = acts.resolve("sched/relay")
    approve(row)
    return row, acts.resolve("sched/extra")


def _settled(*idents):
    ledger = store.read_ledger()
    return all(ledger.waiting(i) is None and _keys(i) == [] for i in idents)


def test_file_only_changes_are_recorded_once_as_one_message(fake, relay, clock, teller,
                                                           site):
    row, extra = _two(fake, site)
    for daemon, path, line in ((row, DROP_IN, "MemoryMax=1G"),
                               (extra, EXTRA_DROP_IN, "CPUWeight=75")):
        fake.differences[("sched", daemon.name)] = moxi.units.Difference(
            "sched", daemon.name, "systemd",
            files=(moxi.units.DiffFile(path, ("[Service]", line), None),))
        assert _state(daemon) == approvals.CHANGED

    a_pass()
    a_pass()

    [message] = store.read_messages()
    assert json.loads(message.rows) == [extra.id, row.id]
    assert "MemoryMax=1G" in message.text and "CPUWeight=75" in message.text
    told = store.read_told()
    for daemon in (row, extra):
        request = store.read_ledger().waiting(daemon.id)
        assert request.code in message.text
        [key] = _keys(daemon.id)
        assert told[key] == message.id


def test_a_press_puts_back_both_daemons_of_a_switch_and_both_are_settled(
        fake, relay, clock, teller, site):
    row, extra = _two(fake, site)
    _own_line(fake, row)
    _own_line(fake, extra, path=EXTRA_DROP_IN)
    a_pass()
    assert len(_texts(teller)) == 1 and not _settled(row.id, extra.id)
    out = _press(row)
    assert out.ok, out.lines
    assert sorted(c for c in fake.calls if c[0] == "put_back_whole") == [
        ("put_back_whole", "sched", "extra"), ("put_back_whole", "sched", "relay")]
    whole = [k for k in fake.kept if daemons.is_whole(k)]
    assert len(set(whole)) == 2
    said = "\n".join(out.lines)
    assert str(DROP_IN) in said and str(EXTRA_DROP_IN) in said
    assert _state(row) == approvals.APPROVED and _settled(row.id, extra.id)
    a_pass()
    assert len(_texts(teller)) == 1


def test_a_press_where_one_daemon_of_the_switch_fails_puts_back_the_other(
        fake, relay, clock, teller, site):
    row, extra = _two(fake, site)
    given = _held(standing(row.id))
    _own_line(fake, row)
    _own_line(fake, extra, path=EXTRA_DROP_IN)
    a_pass()
    fake.put_backs[("sched", "extra")] = {"copy_fails": True}
    out = _press(row)
    said = "\n".join(out.lines)
    assert out.code == 1 and "sched/extra: not all of it is back" in said
    assert "could not copy" in said and str(DROP_IN) in said
    assert daemons.AS_WRITTEN_HOLDS not in said
    # Relay is back; extra's line still differs, and the row reads changed.
    assert fake.differences[("sched", "relay")].changed is False
    assert _state(row) == approvals.CHANGED and _held(standing(row.id)) == given
    # What is left is a version not told yet: the next pass tells it once.
    a_pass()
    a_pass()
    texts = _texts(teller)
    assert len(texts) == 2 and "PATH=/home/you/bin" in texts[1]


def test_a_partial_put_back_says_what_is_left_and_the_watch_tells_it(
        fake, relay, clock, teller):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = _held(standing(row.id))
    _own_line(fake, row)
    a_pass()
    fake.put_backs[("sched", "relay")] = {
        "problem": "the unit file couldn't be written",
        "partial": (moxi.units.DiffFile(DROP_IN, ("[Service]", "MemoryMax=1G"), None),)}
    out = _press(row)
    said = "\n".join(out.lines)
    assert out.code == 1 and "not all of it is back" in said and "MemoryMax=1G" in said
    assert daemons.AS_WRITTEN_HOLDS not in said and daemons.AS_WRITTEN_OTHER not in said
    assert _state(row) == approvals.CHANGED and _held(standing(row.id)) == given
    a_pass()
    a_pass()
    texts = _texts(teller)
    assert len(texts) == 2 and "MemoryMax=1G" in texts[1]


def test_two_presses_at_once_put_back_once(fake, relay, clock, teller, monkeypatch):
    import threading

    row, _ = relay
    fake.with_differs()
    approve(row)
    _own_line(fake, row)
    a_pass()
    drawn = approvals.read_digest(row).value
    real, second, threads = daemons.put_back_whole, [], []

    def with_a_second_press(*args, **kwargs):
        if not threads:
            threads.append(threading.Thread(target=lambda: second.append(_press(row, drawn))))
            threads[0].start()
            # The second press waits on the core lock while this one acts.
            threads[0].join(0.3)
        return real(*args, **kwargs)

    monkeypatch.setattr(daemons, "put_back_whole", with_a_second_press)
    assert _press(row, drawn).ok
    threads[0].join(30)
    [late] = second
    assert late.code == 3, late.lines
    assert len([c for c in fake.calls if c[0] == "put_back_whole"]) == 1
    assert _state(row) == approvals.APPROVED
    a_pass()
    assert len(_texts(teller)) == 1


def test_a_press_between_a_passs_read_and_its_act_is_the_one_put_back(
        fake, relay, clock, teller, monkeypatch):
    row, _ = relay
    fake.with_differs()
    approve(row)
    _own_line(fake, row)
    a_pass()
    drawn, pressed = approvals.read_digest(row).value, []
    _interleaved(monkeypatch, lambda: pressed.append(_press(row, drawn)))
    daemons.run([])
    [out] = pressed
    assert out.ok, out.lines
    assert [c for c in fake.calls if c[0] in ("put_back", "put_back_whole")] == [
        ("put_back_whole", "sched", "relay")]
    assert len(store.read_messages()) == 1 and _state(row) == approvals.APPROVED


def test_a_press_after_an_install_moved_the_row_changes_nothing(
        fake, relay, clock, teller, site):
    row, _ = relay
    fake.with_differs()
    approve(row)
    _own_line(fake, row)
    a_pass()
    drawn = approvals.read_digest(row).value
    _upgrade(site, SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    _record(fake, program=("/opt/moxi/bin/moxi-sched-new",))
    out = _press(acts.resolve("sched/relay"), drawn)
    assert out.code == 3 and "not as the page showed it" in out.lines[0]
    assert not [c for c in fake.calls if c[0] == "put_back_whole"]
    assert not [k for k in fake.kept if daemons.is_whole(k)]
    a_pass()
    a_pass()
    assert not any("was cut off" in t for t in _texts(teller))


def test_a_press_on_a_module_upgraded_and_not_installed_approves_nothing(
        fake, relay, clock, teller, site):
    row, _ = relay
    fake.with_differs()
    approve(row)
    given = _held(standing(row.id))
    _own_line(fake, row)
    a_pass()
    _upgrade(site, SCHED.replace("moxi-sched-relay", "moxi-sched-new"))
    row = acts.resolve("sched/relay")
    out = _press(row)
    assert daemons.AS_WRITTEN_HOLDS not in "\n".join(out.lines)
    assert _held(standing(row.id)) == given and _state(row) != approvals.APPROVED
    assert store.read_ledger().standing(row.id).digest == given[0]
