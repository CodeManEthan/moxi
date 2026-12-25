"""A Moxi module's own daemon that changed since the operator approved it: its program put
back with the copy named, its other changes told and left, an install's change kept, and
a daemon new in an upgrade asked for. Every case runs on the fake supervisor of each
system; nothing starts a real unit."""

from __future__ import annotations

import json
import plistlib
import sys
from contextlib import contextmanager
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


def _plain(value):
    # The form the core's launchd definition gives a value JSON has none for.
    return value.hex() if isinstance(value, bytes) else str(value)


def _plist_fields(ref, body):
    """A plist's definition as the core's launchd backend reads it."""
    return tuple((ref, key, json.dumps(body[key], sort_keys=True, ensure_ascii=False,
                                       separators=(",", ":"), default=_plain))
                 for key in sorted(body))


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
def test_a_program_approved_as_it_stood_that_an_install_writes_back_keeps_the_approval(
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
    [text] = _texts(teller)
    assert "moxi install changed sched/relay" in text
    found = standing(row.id)
    assert found is not None and found.given == given
    assert _state(row) == approvals.APPROVED
    assert [c for c in fake.calls if c[0] == "put_back"] == []
