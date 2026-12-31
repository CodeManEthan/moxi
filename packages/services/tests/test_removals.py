"""The removal listeners of `moxi.services.removals`: each called after the mark with no
lock held; one that raises or can't be loaded leaves the service as it was; a stop
between any two steps, then `remove` again; an earlier mark stays; every form of removal
calls them."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

import moxi.files
import moxi.modules
import moxi.paths
from moxi_services import acts, api, approvals, cli, lifecycle, rows, store

from fake_units import Unit
from removal_kit import Crash, listener
from services_kit import add, adopted, written

PY = sys.executable
OTHER = "linux" if sys.platform == "darwin" else "darwin"
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="adopted timers are wrapped on Linux")


def a_written_daemon(fake, name: str = "web") -> None:
    assert acts.add_written(name, [PY, "-m", "http.server"], enable=True,
                            caller=approvals.PERSON).code == 0
    assert name in fake.written


# --- when a listener is called ----------------------------------------------------------

def test_a_listener_is_called_after_the_mark_with_no_lock_held(fake, site):
    a_written_daemon(fake)
    lis = listener(site)
    seen = {}

    def hook(service_id):
        seen["marked"] = store.get("web").removing
        seen["service"] = api.service("web")
        seen["unit"] = "web" in fake.written
        seen["services lock"] = fake.probe()
        # The core lock is free: a listener may take it, as an add's does.
        with moxi.files.lock(moxi.paths.core_lock(), timeout_s=5.0):
            seen["took the core lock"] = True

    lis.hook = hook
    out = acts.remove("web")
    assert out.code == 0, out
    assert lis.calls == ["services/web"]
    assert seen == {"marked": True, "service": None, "unit": True, "services lock": False,
                    "took the core lock": True}
    assert store.get("web") is None and "web" not in fake.written


def test_without_a_listener_remove_goes_as_before(fake, site):
    a_written_daemon(fake)
    out = acts.remove("web")
    assert out.code == 0 and out.lines[-1] == "services/web removed"


def test_every_listener_is_called_in_name_order_even_after_one_failed(fake, site):
    a_written_daemon(fake)
    first, second = listener(site, "alpha"), listener(site, "beta")
    order = []

    def refuse(service_id):
        order.append("alpha")
        raise first.Stop("the address can't be taken off", "moxi tunnel remove services/web")

    first.hook = refuse
    second.hook = lambda service_id: order.append("beta")
    out = acts.remove("web")
    assert out.code == 3 and order == ["alpha", "beta"]
    assert out.fix == "moxi tunnel remove services/web"
    assert "services/web is not removed: alpha refused: the address can't be taken off" \
        in out.lines
    first.hook = None
    assert acts.remove("web").code == 0
    assert first.calls == second.calls == ["services/web", "services/web"]
    assert store.get("web") is None


# --- a refusal ----------------------------------------------------------------------------

def test_a_listener_that_raises_leaves_the_service_as_it_was(fake, site):
    a_written_daemon(fake)
    before = store.get("web")
    lis = listener(site)

    def refuse(service_id):
        # An install while the row is marked takes its unit away: it is no longer declared.
        del fake.written["web"]
        raise lis.Stop("Tailscale can't be reached", "moxi tunnel remove services/web")

    lis.hook = refuse
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.fix == "moxi tunnel remove services/web"
    assert out.lines[0] == ("services/web is not removed: lis refused: Tailscale can't be "
                            "reached")
    assert out.lines[-1] == "services/web is left as it was"
    row = store.get("web")
    assert not row.removing and row.created == before.created and row.argv == before.argv
    assert "web" in fake.written and fake.written["web"].enabled is True
    assert api.service("web") is not None
    assert all(held for _, held in fake.locked)


def test_a_plain_exception_gives_its_text_and_no_fix(fake, site):
    a_written_daemon(fake)
    lis = listener(site)

    def refuse(service_id):
        raise RuntimeError("boom")

    lis.hook = refuse
    out = acts.remove("web")
    assert out.code == 3 and out.fix is None
    assert "services/web is not removed: lis refused: boom" in out.lines
    assert not store.get("web").removing


@pytest.mark.parametrize("target", ["moxi_gone.listener", "moxi_lis.listener:nothing",
                                    "moxi_lis"])
def test_a_listener_that_cant_be_loaded_leaves_the_service_as_it_was(fake, site, target):
    a_written_daemon(fake)
    listener(site, target=target)
    out = acts.remove("web")
    assert out.code == 3, out
    assert out.lines[0].startswith("services/web is not removed: the removal listener of "
                                   "lis can't be loaded: ")
    assert out.fix == "moxi install lis"
    assert not store.get("web").removing and "web" in fake.written


def test_an_earlier_mark_stays(fake, site):
    a_written_daemon(fake)
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    lis = listener(site)

    def refuse(service_id):
        raise lis.Stop("not now")

    lis.hook = refuse
    out = acts.remove("web")
    assert out.code == 3
    assert "services/web: remove not finished, from an earlier run; it stays marked" \
        in out.lines
    assert store.get("web").removing and api.service("web") is None
    assert acts.start("web").code == 3
    lis.hook = None
    assert acts.remove("web").code == 0 and store.get("web") is None


def test_a_mark_the_refused_run_set_is_taken_back_under_the_lock(fake, site):
    a_written_daemon(fake)
    lis = listener(site)

    def refuse(service_id):
        raise lis.Stop("no")

    lis.hook = refuse
    fake.locked.clear()
    assert acts.remove("web").code == 3
    # The re-apply of the unit is the core's under the lock.
    assert fake.locked and all(held for _, held in fake.locked)
    assert acts.start("web").code == 0


# --- a stop between any two steps, then remove again --------------------------------------

def _stop_in_listener(fake, monkeypatch, lis):
    def crash(service_id):
        raise Crash

    lis.hook = crash


def _stop_after_the_listeners(fake, monkeypatch, lis):
    real = acts._remove_written

    def crash(*args, **kwargs):
        monkeypatch.setattr(acts, "_remove_written", real)
        raise Crash

    monkeypatch.setattr(acts, "_remove_written", crash)


def _stop_between_the_unit_and_the_row(fake, monkeypatch, lis):
    real = acts._forget

    def crash(name):
        monkeypatch.setattr(acts, "_forget", real)
        raise Crash

    monkeypatch.setattr(acts, "_forget", crash)


@pytest.mark.parametrize("stop", [_stop_in_listener, _stop_after_the_listeners,
                                  _stop_between_the_unit_and_the_row])
def test_a_stop_between_any_two_steps_then_remove_again(fake, site, monkeypatch, stop):
    a_written_daemon(fake)
    lis = listener(site)
    other = listener(site, "zeta")
    stop(fake, monkeypatch, lis)
    with pytest.raises(Crash):
        acts.remove("web")
    row = store.get("web")
    assert row is not None and row.removing
    assert api.service("web") is None
    assert acts.start("web").code == 3
    assert acts.add_written("web", [PY]).code == 3
    lis.hook = None
    out = acts.remove("web")
    assert out.code == 0, out
    assert store.get("web") is None and "web" not in fake.written
    # The second run called every listener again.
    assert lis.calls == ["services/web", "services/web"]
    assert other.calls[-1] == "services/web"


def test_a_stop_between_two_listeners_then_remove_again(fake, site):
    a_written_daemon(fake)
    first, second = listener(site, "alpha"), listener(site, "beta")

    def crash(service_id):
        raise Crash

    second.hook = crash
    with pytest.raises(Crash):
        acts.remove("web")
    assert store.get("web").removing and first.calls == ["services/web"]
    second.hook = None
    assert acts.remove("web").code == 0
    assert first.calls == second.calls == ["services/web", "services/web"]


def test_a_stop_after_the_mark_then_remove_again(fake, site):
    a_written_daemon(fake)
    # Step 1 alone, as a run stopped right after it leaves it.
    store.write(lambda c: store.set_removing(c, "web", by="test"))
    lis = listener(site)
    assert acts.remove("web").code == 0
    assert lis.calls == ["services/web"] and store.get("web") is None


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
    lis = listener(site)
    marked = []
    lis.hook = lambda service_id: marked.append(store.get("web").removing)
    out = acts.remove("web")
    assert out.code == 0, out
    assert lis.calls == ["services/web"] and marked == [True]
    assert store.get("web") is None


@pytest.mark.parametrize("form", FORMS)
def test_every_form_of_removal_is_stopped_by_a_refusal(fake, site, monkeypatch, form):
    form(fake, monkeypatch)
    before = store.get("web")
    lis = listener(site)

    def refuse(service_id):
        raise lis.Stop("no")

    lis.hook = refuse
    out = acts.remove("web")
    assert out.code == 3, out
    after = store.get("web")
    assert after is not None and not after.removing
    kept = [f for f in after._fields if f not in ("changed", "changed_by")]
    assert [getattr(after, f) for f in kept] == [getattr(before, f) for f in kept]


def test_a_module_row_calls_no_listener(fake, site):
    lis = listener(site)
    assert acts.remove("services/alerts").code == 3
    assert lis.calls == []


def test_moxi_services_remove_calls_the_listeners(fake, site, capsys):
    a_written_daemon(fake)
    lis = listener(site)

    def refuse(service_id):
        raise lis.Stop("the address stays on", "moxi tunnel remove services/web")

    lis.hook = refuse
    code = cli.main(["remove", "web"])
    err = capsys.readouterr().err
    assert code == 3 and "lis refused: the address stays on" in err
    assert "moxi tunnel remove services/web" in err
    lis.hook = None
    assert cli.main(["remove", "web"]) == 0
    assert lis.calls == ["services/web", "services/web"]


@LINUX
def test_an_uninstall_of_services_calls_the_listeners(fake, site):
    fake.foreign["backup.timer"] = Unit("timer", enabled=True)
    assert acts.add_adopted("backup", "backup.timer", enable=False).code == 0
    lis = listener(site)

    def refuse(service_id):
        raise lis.Stop("no")

    lis.hook = refuse
    with pytest.raises(moxi.modules.Refused):
        lifecycle.teardown()
    assert store.get("backup") is not None and "backup.timer" in fake.wrapped
    lis.hook = None
    lifecycle.teardown()
    assert lis.calls == ["services/backup", "services/backup"]
    assert store.get("backup") is None
