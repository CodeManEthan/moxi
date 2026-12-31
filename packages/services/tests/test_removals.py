"""The removal listeners of `moxi.services.removals`: each called after the mark, with no
lock held, in a child process of its own with a limit; one that refuses, can't be loaded,
can't be listed or doesn't end in time leaves the service as it was and nothing of it
running; a stop between any two steps, then `remove` again; an earlier mark stays; two
removals of one service never cross; every form of removal calls them; an uninstall calls
none and refuses while a package with a listener is installed."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

import moxi.config
import moxi.files
import moxi.modules
import moxi.paths
from moxi_services import acts, api, approvals, cli, lifecycle, removals, rows, state, store
from moxi_services import units as declared_units

from fake_units import Unit
from removal_kit import end, gone, listener
from services_kit import add, adopted, written

PY = sys.executable
OTHER = "linux" if sys.platform == "darwin" else "darwin"
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="adopted timers are wrapped on Linux")
REASON = "its record of services/web can't be closed"
FIX = "moxi widgets forget services/web"


class Crash(BaseException):  # noqa: N818 -- a stand-in for the process dying, never caught
    """The process stopping where it is raised: nothing in services catches it."""


def a_written_daemon(fake, name: str = "web") -> None:
    assert acts.add_written(name, [PY, "-m", "http.server"], enable=True,
                            caller=approvals.PERSON).code == 0
    assert name in fake.written


def in_thread(fn, *args):
    """Run `fn(*args)` in a thread; its result, once joined, is `box[0]`."""
    box: list = []
    thread = threading.Thread(target=lambda: box.append(fn(*args)), daemon=True)
    thread.start()
    return thread, box


# --- when a listener is called ----------------------------------------------------------

def test_a_listener_is_called_after_the_mark_with_no_lock_held(fake, site, monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    out = acts.remove("web")
    assert out.code == 0, out
    assert lis.ids == ["services/web"]
    seen = lis.calls[0]
    # In a child process of its own: marked, service() gives None, no lock held, and the
    # core lock free for the listener to take.
    assert seen["pid"] != os.getpid()
    assert (seen["marked"], seen["service"], seen["core_lock_held"],
            seen["took_the_core_lock"]) == (True, False, False, True)
    assert store.get("web") is None and "web" not in fake.written


def test_without_a_listener_remove_goes_as_before(fake, site):
    a_written_daemon(fake)
    out = acts.remove("web")
    assert out.code == 0 and out.lines[-1] == "services/web removed"


def test_every_listener_is_called_in_name_order_even_after_one_failed(fake, site,
                                                                      monkeypatch):
    a_written_daemon(fake)
    first, second = listener(site, monkeypatch, "alpha"), listener(site, monkeypatch, "beta")
    first.plan(call="refuse", reason=REASON, fix=FIX)
    out = acts.remove("web")
    assert out.code == 3, out
    assert first.calls[0]["t"] < second.calls[0]["t"]
    assert out.fix == FIX
    assert f"services/web is not removed: alpha refused: {REASON}" in out.lines
    first.plan()
    assert acts.remove("web").code == 0
    assert first.ids == second.ids == ["services/web", "services/web"]
    assert store.get("web") is None


# --- a refusal ----------------------------------------------------------------------------

def test_a_listener_that_refuses_leaves_the_service_as_it_was(fake, site, monkeypatch):
    a_written_daemon(fake)
    before = store.get("web")
    unit = fake.written["web"]
    lis = listener(site, monkeypatch)
    lis.plan(call="refuse", reason=REASON, fix=FIX)
    fake.calls.clear()
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.fix == FIX
    assert out.lines[0] == f"services/web is not removed: widgets refused: {REASON}"
    assert out.lines[-1] == "services/web is left as it was"
    row = store.get("web")
    assert not row.removing and row.created == before.created and row.argv == before.argv
    # Nothing was applied, started or stopped: the unit is the one it was.
    assert fake.written["web"] is unit and unit.enabled is True
    assert not [c for c in fake.calls if c[0] in ("apply", "start", "stop", "enable")]
    assert api.service("web") is not None


def test_an_install_while_the_listeners_run_keeps_the_unit(fake, site, monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    lis.plan(call="wait", then="refuse")
    thread, box = in_thread(acts.remove, "web")
    lis.pid_of("waiting")
    # What an install plans from: the marked row is still declared, so its unit stays.
    assert "web" in declared_units.declared().get("daemons", {})
    lis.go()
    thread.join(30)
    assert box[0].code == 3 and box[0].lines[-1] == "services/web is left as it was"
    assert "web" in fake.written


def test_a_refusal_with_the_unit_gone_says_so(fake, site, monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    lis.plan(call="wait", then="refuse")
    thread, box = in_thread(acts.remove, "web")
    lis.pid_of("waiting")
    del fake.written["web"]  # taken away by hand, or by an older services
    lis.go()
    thread.join(30)
    assert box[0].code == 3
    assert box[0].lines[-1] == ("services/web is kept, but its unit is not there; "
                                "`moxi install services` writes it again")


def test_a_plain_exception_gives_its_text_and_no_fix(fake, site, monkeypatch):
    a_written_daemon(fake)
    listener(site, monkeypatch).plan(call="plain", reason="boom")
    out = acts.remove("web")
    assert out.code == 3 and out.fix is None
    assert "services/web is not removed: widgets refused: boom" in out.lines
    assert not store.get("web").removing


@pytest.mark.parametrize("target,at_import", [
    ("moxi_gone.listener", None), ("moxi_widgets.listener:nothing", None),
    ("moxi_widgets", None), (None, "raise"), (None, "exit")])
def test_a_listener_that_cant_be_loaded_leaves_the_service_as_it_was(
        fake, site, monkeypatch, target, at_import):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch, target=target)
    lis.plan(**({"import": at_import} if at_import else {}))
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.lines[0].startswith("services/web is not removed: the removal listener of "
                                   "widgets can't be loaded: ")
    if at_import == "exit":
        assert "SystemExit" in out.lines[0]
    # Both ways out: the package installed again, or uninstalled first.
    assert out.fix == ("install widgets again (moxi install widgets), or uninstall it "
                       "first: moxi uninstall widgets")
    assert not store.get("web").removing and "web" in fake.written


def test_a_list_of_listeners_that_cant_be_read_whole_refuses(fake, site, monkeypatch):
    from importlib import metadata

    a_written_daemon(fake)
    lis = listener(site, monkeypatch, "zeta")
    real = metadata.distributions

    class Broken:
        _path = "/site/moxi_broken-0.1.0.dist-info"

        @property
        def metadata(self):
            raise OSError("its METADATA can't be read")

    monkeypatch.setattr(metadata, "distributions", lambda: [Broken(), *real()])
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.lines[0] == (
        "services/web is not removed: the list of removal listeners can't be read whole: "
        "the metadata of the installed package at /site/moxi_broken-0.1.0.dist-info "
        "can't be read (its METADATA can't be read)")
    assert not store.get("web").removing
    # The listeners it could read are called all the same.
    assert lis.ids == ["services/web"]


# --- a listener that doesn't end ----------------------------------------------------------

@pytest.fixture
def short(monkeypatch):
    """Each listener's call has 4 seconds."""
    monkeypatch.setattr(removals, "TIMEOUT_S", 4.0)


@pytest.mark.parametrize("plan", [{"import": "hang"}, {"call": "hang"}, {"call": "child"},
                                  {"call": "escaping child"}])
def test_a_listener_that_hangs_is_ended_and_leaves_the_service_as_it_was(
        fake, site, monkeypatch, short, plan):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    lis.plan(**plan)
    out = acts.remove("web")
    assert out.code == 3, out
    assert "services/web is not removed: widgets did not answer within 4 s, and its call " \
           "was ended" in out.lines
    assert out.lines[-1] == "services/web is left as it was"
    assert out.fix == "moxi services remove web"
    assert not store.get("web").removing and "web" in fake.written
    pids = [lis.pid_of(what, wait_s=0) for what in ("importing", "calling", "child")
            if (lis.kit_dir / what).exists()]
    assert pids
    try:
        assert all(gone(pid, wait_s=5) for pid in pids)
    finally:
        for pid in pids:
            end(pid)


def test_a_call_of_which_something_cant_be_ended_keeps_the_mark(fake, site, monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    real = removals.running
    monkeypatch.setattr(removals, "running", lambda tag: (4242,))
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.lines[-1] == (
        "services/web: the removal is not finished, since something of a listener's call "
        "still runs (pid 4242); it stays marked, and `moxi services remove web` goes on "
        "once that has ended")
    assert store.get("web").removing and api.service("web") is None
    # While it runs, a removal again calls nothing.
    assert acts.remove("web").code == 3 and lis.ids == ["services/web"]
    monkeypatch.setattr(removals, "running", real)
    assert acts.remove("web").code == 0 and store.get("web") is None
    assert lis.ids == ["services/web", "services/web"]


@pytest.mark.parametrize("plan", ["child", "escaping child"])
def test_services_ended_while_a_listener_runs_ends_it_then_remove_again(
        fake, site, monkeypatch, plan):
    add(**written("web", platform=OTHER))  # no unit here: nothing reaches a supervisor
    lis = listener(site, monkeypatch)
    lis.plan(call=plan)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(p for p in sys.path if p))
    services = subprocess.Popen(
        [PY, "-c", "import sys; from moxi_services import acts; "
                   "sys.exit(acts.remove('web').code)"], env=env)
    try:
        child = lis.pid_of("child")
        call = lis.calls[0]["pid"]
        services.kill()
        services.wait(30)
        assert gone(call) and gone(child)
    finally:
        end(services.pid)
        for pid in [lis.pid_of(what, wait_s=0) for what in ("child",)
                    if (lis.kit_dir / what).exists()]:
            end(pid)
    assert store.get("web").removing
    lis.plan()
    out = acts.remove("web")
    assert out.code == 0, out
    assert store.get("web") is None and len(lis.ids) == 2


# --- an earlier mark ------------------------------------------------------------------------

def test_an_earlier_mark_stays(fake, site, monkeypatch):
    a_written_daemon(fake)
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    lis = listener(site, monkeypatch)
    lis.plan(call="refuse", reason="not now")
    out = acts.remove("web")
    assert out.code == 3
    assert "services/web: remove not finished, from an earlier run; it stays marked" \
        in out.lines
    assert store.get("web").removing and api.service("web") is None
    assert acts.start("web").code == 3
    lis.plan()
    assert acts.remove("web").code == 0 and store.get("web") is None


def test_a_mark_the_refused_run_set_is_taken_back_under_the_lock(fake, site, monkeypatch):
    a_written_daemon(fake)
    listener(site, monkeypatch).plan(call="refuse", reason="no")
    real = store.set_removing
    held = []

    def watched(conn, name, *, removing=True, by):
        held.append((removing, moxi.files.lock_held(moxi.paths.core_lock())))
        return real(conn, name, removing=removing, by=by)

    monkeypatch.setattr(store, "set_removing", watched)
    assert acts.remove("web").code == 3
    assert held == [(True, True), (False, True)]
    assert acts.start("web").code == 0


# --- two removals of one service --------------------------------------------------------

def test_a_second_removal_while_one_runs_is_refused(fake, site, monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    lis.plan(call="wait")
    thread, box = in_thread(acts.remove, "web")
    lis.pid_of("waiting")
    second = acts.remove("web")
    assert second.code == 3
    assert second.lines[-1].startswith("services/web: another removal of it is running")
    assert lis.ids == ["services/web"] and store.get("web").removing
    lis.go()
    thread.join(30)
    assert box[0].code == 0 and store.get("web") is None


@pytest.mark.parametrize("then", [None, "refuse"])
def test_a_removal_never_acts_on_a_service_added_under_its_name_meanwhile(
        fake, site, monkeypatch, then):
    add(**adopted("web", kind="daemon", unit="web.service"))
    fake.foreign["web.service"] = Unit("daemon", enabled=True)
    lis = listener(site, monkeypatch)
    lis.plan(call="wait", then=then)
    thread, box = in_thread(acts.remove, "web")
    lis.pid_of("waiting")
    # Past every guard: the row goes and another of its name comes, with another unit.
    store.write(lambda c: store.delete(c, "web"))
    add(**adopted("web", kind="daemon", unit="other.service"))
    replacement = store.get("web")
    lis.go()
    thread.join(30)
    assert box[0].code == 3, box[0]
    assert box[0].lines[-1].endswith("is no longer the service this removal marked; it "
                                     "is left alone")
    assert store.get("web") == replacement


def test_a_removal_refuses_a_service_added_again_before_its_mark(fake, site, monkeypatch):
    add(**adopted("web", kind="daemon", unit="web.service"))
    fake.foreign["web.service"] = Unit("daemon", enabled=True)
    lis = listener(site, monkeypatch)
    real = acts._claim

    def replaced(row):
        # Resolved, and the claim not yet taken: the row goes and another of its name
        # comes, as after a first removal that ended meanwhile.
        store.write(lambda c: store.delete(c, "web"))
        add(**adopted("web", kind="daemon", unit="other.service"))
        return real(row)

    monkeypatch.setattr(acts, "_claim", replaced)
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.lines[-1] == ("services/web was added again meanwhile, so this removal is "
                             "refused and nothing is marked; `moxi services remove web` "
                             "removes the one there now")
    assert out.fix == "moxi services remove web"
    now = store.get("web")
    assert now is not None and now.unit == "other.service" and not now.removing
    assert lis.ids == []


# --- a stop between any two steps, then remove again --------------------------------------

def _stop_in_listener(fake, monkeypatch, lis):
    real = removals.call

    def crash(*args, **kwargs):
        monkeypatch.setattr(removals, "call", real)
        real(*args, **kwargs)
        raise Crash

    monkeypatch.setattr(removals, "call", crash)


def _stop_after_the_listeners(fake, monkeypatch, lis):
    real = acts._remove_written

    def crash(*args, **kwargs):
        monkeypatch.setattr(acts, "_remove_written", real)
        raise Crash

    monkeypatch.setattr(acts, "_remove_written", crash)


def _stop_between_the_unit_and_the_row(fake, monkeypatch, lis):
    real = acts._forget

    def crash(name, **kwargs):
        monkeypatch.setattr(acts, "_forget", real)
        raise Crash

    monkeypatch.setattr(acts, "_forget", crash)


@pytest.mark.parametrize("stop", [_stop_in_listener, _stop_after_the_listeners,
                                  _stop_between_the_unit_and_the_row])
def test_a_stop_between_any_two_steps_then_remove_again(fake, site, monkeypatch, stop):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    other = listener(site, monkeypatch, "zeta")
    stop(fake, monkeypatch, lis)
    with pytest.raises(Crash):
        acts.remove("web")
    row = store.get("web")
    assert row is not None and row.removing
    assert api.service("web") is None
    assert acts.start("web").code == 3
    assert acts.add_written("web", [PY]).code == 3
    out = acts.remove("web")
    assert out.code == 0, out
    assert store.get("web") is None and "web" not in fake.written
    # The second run called every listener again.
    assert lis.ids == ["services/web", "services/web"]
    assert other.ids[-1] == "services/web"


def test_an_install_after_a_stop_once_the_unit_went_writes_it_not_again(fake, site,
                                                                         monkeypatch):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    _stop_between_the_unit_and_the_row(fake, monkeypatch, lis)
    with pytest.raises(Crash):
        acts.remove("web")
    assert store.get("web").removing and "web" not in fake.written
    # What an install or an upgrade runs: plan services' units and apply the plan.
    fake.calls.clear()
    changes = fake.plan("services")
    assert not [c for c in changes if c.name == "web"]
    fake.apply(changes, say=lambda line: None)
    assert "web" not in fake.written and not fake.acts()
    assert "web" not in declared_units.declared().get("daemons", {})
    out = acts.remove("web")
    assert out.code == 0, out
    assert store.get("web") is None and lis.ids == ["services/web", "services/web"]
    # A row added again under its name is its own, and declared.
    a_written_daemon(fake)
    assert "web" in declared_units.declared()["daemons"]


def test_a_stop_after_the_mark_then_remove_again(fake, site, monkeypatch):
    a_written_daemon(fake)
    # Step 1 alone, as a run stopped right after it leaves it.
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    lis = listener(site, monkeypatch)
    assert acts.remove("web").code == 0
    assert lis.ids == ["services/web"] and store.get("web") is None


@LINUX
def test_a_stop_after_an_on_timers_key_went_leaves_it_on(fake, site, monkeypatch):
    fake.foreign["web.timer"] = Unit("timer", enabled=True)
    assert acts.add_adopted("web", "web.timer", enable=True,
                            caller=approvals.PERSON).code == 0
    assert state.key_on("web") is True
    _stop_between_the_unit_and_the_row(fake, monkeypatch, None)
    with pytest.raises(Crash):
        acts.remove("web")
    assert "web.timer" not in fake.wrapped
    fake.calls.clear()
    out = acts.remove("web")
    assert out.code == 0, out
    # The schedule was put back as it was: the retry leaves it alone.
    assert fake.foreign["web.timer"].enabled is True
    assert not [c for c in fake.calls if c[0] == "disable"]
    assert store.get("web") is None


# --- an act that read the row before the mark -------------------------------------------

@pytest.mark.parametrize("act", ["start", "stop", "restart", "disable"])
def test_an_act_that_read_the_row_before_the_mark_is_refused(fake, site, monkeypatch, act):
    a_written_daemon(fake)
    stale = store.get("web")
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    real = acts.resolve
    monkeypatch.setattr(acts, "resolve", lambda ident: stale if ident == "web" else real(ident))
    fake.calls.clear()
    out = getattr(acts, act)("web")
    assert out.code == 3, out
    assert not [c for c in fake.calls if c[0] in ("apply", "start", "stop", "restart",
                                                  "disable")]
    assert store.get("web").enabled is True


def test_an_act_on_a_row_removed_and_added_again_meanwhile_is_refused(fake, monkeypatch):
    a_written_daemon(fake)
    stale = store.get("web")
    assert acts.remove("web").code == 0
    a_written_daemon(fake)
    real = acts.resolve
    monkeypatch.setattr(acts, "resolve", lambda ident: stale if ident == "web" else real(ident))
    out = acts.stop("web")
    assert out.code == 3 and "was removed while this act waited" in out.lines[-1]


def test_a_note_on_a_row_being_removed_is_refused(fake):
    a_written_daemon(fake)
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    out = acts.note("web", "comms:1", by="test")
    assert out.code == 3, out
    assert store.read_ledger().note("services/web") is None


# --- every form of removal ----------------------------------------------------------------

def _written(fake, monkeypatch):
    a_written_daemon(fake)


def _written_off(fake, monkeypatch):
    assert acts.add_written("web", [PY]).code == 0


def _adopted_daemon(fake, monkeypatch):
    fake.foreign["web.service"] = Unit("daemon", enabled=True, active=True)
    assert acts.add_adopted("web", "web.service", enable=True,
                            caller=approvals.PERSON).code == 0


def _of_another_system(fake, monkeypatch):
    add(**written("web"))
    monkeypatch.setattr(rows, "sys", SimpleNamespace(platform=OTHER))


def _adopted_of_another_system(fake, monkeypatch):
    add(**adopted("web", platform=OTHER))


def _with_no_supervisor(fake, monkeypatch):
    add(**written("web"))
    fake.supervisor = None


def _on_an_editable_install(fake, monkeypatch):
    add(**written("web"))
    fake.written["web"] = Unit("daemon")
    fake.plan_as = ("refuse", "editable", "an editable install")


FORMS = [_written, _written_off, _adopted_daemon, _of_another_system,
         _adopted_of_another_system, _with_no_supervisor, _on_an_editable_install]
if sys.platform == "linux":
    def _wrapped_timer(fake, monkeypatch):
        fake.foreign["web.timer"] = Unit("timer", enabled=True)
        assert acts.add_adopted("web", "web.timer", enable=False,
                                caller=approvals.PERSON).code == 0
        assert "web.timer" in fake.wrapped

    def _wrapped_timer_with_no_systemd(fake, monkeypatch):
        _wrapped_timer(fake, monkeypatch)
        fake.supervisor = None

    FORMS += [_wrapped_timer, _wrapped_timer_with_no_systemd]


@pytest.mark.parametrize("form", FORMS)
def test_every_form_of_removal_calls_the_listeners(fake, site, monkeypatch, form):
    form(fake, monkeypatch)
    lis = listener(site, monkeypatch)
    out = acts.remove("web")
    assert out.code == 0, out
    assert lis.ids == ["services/web"] and lis.calls[0]["marked"] is True
    assert store.get("web") is None


@pytest.mark.parametrize("form", FORMS)
def test_every_form_of_removal_is_stopped_by_a_refusal(fake, site, monkeypatch, form):
    form(fake, monkeypatch)
    before = store.get("web")
    listener(site, monkeypatch).plan(call="refuse", reason="no")
    out = acts.remove("web")
    assert out.code == 3, out
    after = store.get("web")
    assert after is not None and not after.removing
    kept = [f for f in after._fields if f not in ("changed", "changed_by")]
    assert [getattr(after, f) for f in kept] == [getattr(before, f) for f in kept]


def test_a_module_row_calls_no_listener(fake, site, monkeypatch):
    lis = listener(site, monkeypatch)
    assert acts.remove("services/alerts").code == 3
    assert lis.calls == []


def test_moxi_services_remove_calls_the_listeners(fake, site, monkeypatch, capsys):
    a_written_daemon(fake)
    lis = listener(site, monkeypatch)
    lis.plan(call="refuse", reason=REASON, fix=FIX)
    code = cli.main(["remove", "web"])
    err = capsys.readouterr().err
    assert code == 3 and f"widgets refused: {REASON}" in err
    assert FIX in err
    lis.plan()
    assert cli.main(["remove", "web"]) == 0
    assert lis.ids == ["services/web", "services/web"]


# --- an uninstall of services -----------------------------------------------------------

@pytest.mark.parametrize("form", [_written, _adopted_daemon, _adopted_of_another_system])
def test_an_uninstall_is_refused_while_a_package_with_a_listener_is_installed(
        fake, site, monkeypatch, form):
    form(fake, monkeypatch)
    before = store.get("web")
    lis = listener(site, monkeypatch)
    with pytest.raises(moxi.modules.Refused) as refused:
        lifecycle.teardown()
    text = str(refused.value)
    assert "moxi services remove web" in text and "widgets must hear of each removal" in text
    assert "moxi uninstall widgets" in text
    assert lis.calls == [] and store.get("web") == before


@LINUX
def test_an_uninstall_refused_for_a_listener_changes_nothing_of_an_adopted_timer(
        fake, site, monkeypatch):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    assert acts.add_adopted("backup", "backup.timer", enable=False).code == 0
    lis = listener(site, monkeypatch)
    with pytest.raises(moxi.modules.Refused):
        lifecycle.teardown()
    assert store.get("backup") is not None and "backup.timer" in fake.wrapped
    assert lis.calls == []
    # Once removed the ordinary way, with the listener called, the uninstall goes on.
    assert acts.remove("backup").code == 0 and lis.ids == ["services/backup"]
    lifecycle.teardown()


def test_an_uninstall_with_a_list_that_cant_be_read_whole_is_refused(fake, site,
                                                                     monkeypatch):
    add(**adopted("backup", platform=OTHER))
    monkeypatch.setattr(removals, "listing",
                        lambda: removals.Listing((), "the metadata of a package can't be read"))
    with pytest.raises(moxi.modules.Refused) as refused:
        lifecycle.teardown()
    assert "the list of removal listeners can't be read whole" in str(refused.value)


@LINUX
def test_an_uninstall_without_a_listener_goes_as_before(fake, site, monkeypatch):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    assert acts.add_adopted("backup", "backup.timer", enable=False).code == 0
    called = []
    monkeypatch.setattr(removals, "call", lambda *a, **k: called.append(a))
    lifecycle.teardown()
    assert store.get("backup") is None and called == []


def test_an_uninstall_with_a_listener_and_no_services_goes_on(fake, site, monkeypatch):
    lis = listener(site, monkeypatch)
    lifecycle.teardown()
    assert lis.calls == []

