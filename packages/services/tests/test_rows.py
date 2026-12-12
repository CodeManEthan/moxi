"""Names, ids, foreign unit names, schedules, and the module rows read from declarations."""

from __future__ import annotations

import pytest

from moxi_services import rows
from moxi_services.errors import Refused, Usage


# --- names and ids ----------------------------------------------------------------------

@pytest.mark.parametrize("name", ["web", "portfolio-web", "a1", "x-2-y"])
def test_a_valid_name(name):
    assert rows.check_name(name) == name


@pytest.mark.parametrize("name", ["", "Web", "web_1", "-web", "web-", "a--b", "a.b",
                                  "services/web", None, 3])
def test_an_invalid_name_is_a_usage_error(name):
    with pytest.raises(Usage) as caught:
        rows.check_name(name)
    assert caught.value.exit_code == 2


@pytest.mark.parametrize("text,parsed", [
    ("web", ("services", "web")),
    ("services/web", ("services", "web")),
    ("notes/snapshot", ("notes", "snapshot")),
    ("comms/daemon", ("comms", "daemon")),
])
def test_ids_name_user_rows_and_module_rows(text, parsed):
    assert rows.parse_id(text) == parsed
    assert rows.row_id(*parsed) == (text if "/" in text else f"services/{text}")


@pytest.mark.parametrize("text", ["", "/web", "web/", "a/b/c", "Notes/x", "notes/X",
                                  "no-tes/x", None])
def test_a_malformed_id_is_refused_as_an_unknown_id(text):
    with pytest.raises(Refused) as caught:
        rows.parse_id(text)
    assert caught.value.exit_code == 3
    assert "moxi services list" in caught.value.fix


def test_is_user_names_only_the_services_half():
    assert rows.is_user("services") and not rows.is_user("notes")


# --- foreign units ----------------------------------------------------------------------

@pytest.mark.parametrize("ref,backend,timer,kind", [
    ("backup.timer", "systemd", False, "timer"),
    ("backup.timer", "systemd", True, "timer"),
    ("web.service", "systemd", False, "daemon"),
    ("com.example.web", "launchd", False, "daemon"),
    ("com.example.nightly", "launchd", True, "timer"),
    ("\\Backups\\nightly", "schtasks", True, "timer"),
    ("\\X\\y", "schtasks", False, "daemon"),
])
def test_a_foreign_unit_takes_its_kind(ref, backend, timer, kind):
    assert rows.check_ref(ref, backend, is_timer=timer) == kind


@pytest.mark.parametrize("ref,backend", [
    ("moxi-notes-snapshot.timer", "systemd"),
    ("moxi-services-web.service", "systemd"),
    ("moxi.services.web", "launchd"),
    ("\\Moxi\\services-web", "schtasks"),
    ("\\moxi\\notes-snapshot", "schtasks"),
    ("Moxi\\x", "schtasks"),
])
def test_a_unit_in_moxis_own_namespace_is_refused(ref, backend):
    with pytest.raises(Refused) as caught:
        rows.check_ref(ref, backend)
    assert caught.value.exit_code == 3
    assert "own unit namespace" in caught.value.reason


@pytest.mark.parametrize("ref,backend", [
    ("moxi-h3f9a2c1d-comms-daemon.service", "systemd"),
    ("moxi-h3f9a2c1d-comms-daemon.socket", "systemd"),
    ("moxi-h3f9a2c1d-notes-snapshot.timer", "systemd"),
    ("moxi.h3f9a2c1d.comms.daemon", "launchd"),
    ("\\Moxi\\h3f9a2c1d\\comms-daemon", "schtasks"),
])
def test_a_tagged_homes_unit_is_refused_as_moxis_own(ref, backend):
    """A home given by MOXI_HOME puts its tag after the namespace prefix, so its units are
    still moxi's own, whichever home wrote them."""
    with pytest.raises(Refused) as caught:
        rows.check_ref(ref, backend)
    assert caught.value.exit_code == 3
    assert "own unit namespace" in caught.value.reason


def test_a_systemd_unit_of_another_type_is_refused():
    with pytest.raises(Refused):
        rows.check_ref("web.socket", "systemd")


def test_timer_on_a_systemd_service_is_a_usage_error():
    with pytest.raises(Usage):
        rows.check_ref("web.service", "systemd", is_timer=True)


@pytest.mark.parametrize("ref", ["", " web.service", "a\nb", None])
def test_an_empty_or_odd_ref_is_a_usage_error(ref):
    with pytest.raises(Usage):
        rows.check_ref(ref, "systemd")


def test_no_supervisor_refuses_adoption():
    with pytest.raises(Refused):
        rows.check_ref("web.service", None)


def test_a_triggered_ref_is_a_systemd_service():
    assert rows.check_ref("x@failure.service", "systemd", triggered=True) == "triggered"
    with pytest.raises(Usage) as timer:
        rows.check_ref("x@failure.service", "systemd", is_timer=True, triggered=True)
    assert timer.value.reason == "--triggered takes no --timer"
    with pytest.raises(Refused) as suffix:
        rows.check_ref("x.timer", "systemd", triggered=True)
    assert suffix.value.reason == ("x.timer is not a .service; --triggered adopts a "
                                   "service another unit starts")
    for backend in ("launchd", "schtasks", None):
        with pytest.raises(Refused) as caught:
            rows.check_ref("x@failure.service", backend, triggered=True)
        assert caught.value.reason == ("only systemd starts a unit when another unit's "
                                       "run ends")


# --- schedules --------------------------------------------------------------------------

@pytest.mark.parametrize("schedule", [
    {"every": "1m"}, {"every": "24h"}, {"every": "90m"}, {"at": ["00:00", "23:59"]},
    {"at": ["09:00"], "days": ["mon", "sun"]},
])
def test_a_schedule_in_the_cores_form(schedule):
    rows.check_schedule(**schedule)


@pytest.mark.parametrize("schedule", [
    {}, {"every": "5m", "at": ["09:00"]}, {"every": "0m"}, {"every": "25h"},
    {"every": "1441m"}, {"every": "5s"}, {"every": 5}, {"every": "5m", "days": ["mon"]},
    {"at": []}, {"at": ["24:00"]}, {"at": "09:00"}, {"at": ["09:00"], "days": []},
    {"at": ["09:00"], "days": ["Mon"]},
])
def test_a_schedule_out_of_form_is_a_usage_error(schedule):
    with pytest.raises(Usage):
        rows.check_schedule(**schedule)


def _adopted(**fields):
    base = dict(name="backup", form="adopted", kind="timer", unit="backup.timer",
                platform="linux")
    return {**base, **fields}


@pytest.mark.parametrize("schedule", [
    {}, {"every": "5m"}, {"at": ["08:00", "09:00"]}, {"at": ["09:00"], "days": ["mon"]},
])
def test_an_adopted_timer_may_record_the_schedule_its_unit_runs_on(schedule):
    rows.check_fields(_adopted(**schedule))


@pytest.mark.parametrize(("fields", "said"), [
    (_adopted(kind="daemon", unit="web.service", every="5m"), "a daemon takes no schedule"),
    (_adopted(kind="daemon", unit="web.service", at=["09:00"]), "a daemon takes no schedule"),
    (_adopted(days=["mon"]), "exactly one of --every and --at"),
    (_adopted(every="5m", days=["mon"]), "--days goes with --at"),
    (_adopted(every="5m", at=["09:00"]), "exactly one of --every and --at"),
    (_adopted(every="25h"), "--every '25h'"),
    (_adopted(cwd="/srv"), "an adopted row has no cwd"),
])
def test_an_adopted_rows_schedule_out_of_place_is_a_usage_error(fields, said):
    with pytest.raises(Usage) as caught:
        rows.check_fields(fields)
    assert said in caught.value.reason


def test_a_triggered_row_is_adopted_and_takes_no_schedule():
    rows.check_fields(_adopted(name="note", kind="triggered", unit="x@failure.service"))
    with pytest.raises(Usage) as written:
        rows.check_fields(dict(name="note", form="written", kind="triggered",
                               argv=["/bin/true"], platform="linux"))
    assert "give --unit REF.service" in written.value.reason
    with pytest.raises(Usage) as scheduled:
        rows.check_fields(_adopted(name="note", kind="triggered",
                                   unit="x@failure.service", every="15m"))
    assert scheduled.value.reason == "--triggered takes no schedule"


def test_a_systemd_service_with_a_schedule_is_pointed_at_its_timer_not_at_timer():
    # --timer on a .service is refused by check_ref, so the hint can't send the user there.
    with pytest.raises(Usage) as caught:
        rows.check_fields(_adopted(kind="daemon", unit="web.service", every="5m"))
    assert "--timer" not in caught.value.reason
    assert "web.service is a service; adopt the .timer that starts it" in caught.value.reason
    with pytest.raises(Usage) as caught:
        rows.check_ref("web.service", "systemd", is_timer=True)
    assert "leave out --timer" in caught.value.reason


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_a_daemon_with_a_schedule_elsewhere_is_told_to_add_timer(platform):
    fields = _adopted(kind="daemon", unit="web", every="5m", platform=platform)
    with pytest.raises(Usage) as caught:
        rows.check_fields(fields)
    assert caught.value.reason == "a daemon takes no schedule; add --timer for a timer"
    assert rows.check_ref("web", "launchd" if platform == "darwin" else "schtasks",
                          is_timer=True) == "timer"


# --- module rows ------------------------------------------------------------------------

JOTTER = '''
SUMMARY = "jotter"
SETTINGS = None
DAEMONS = {"sync": {"command": "moxi-jotter-sync", "doc": "keep the jottings in sync",
                    "platforms": ["linux"]}}
TIMERS = {"snapshot": {"command": "moxi-jotter-snapshot", "every": "5m",
                       "switch": "snapshot.enabled", "doc": "commit a snapshot"}}
'''

BROKEN_FROM = '''
SUMMARY = "late"
DAEMONS = {"steady": {"command": "moxi-late-steady"}}
UNITS_FROM = "moxi_late.more:declared"
'''

LATE_MORE = '''
def declared():
    raise RuntimeError("the table is gone")
'''

RUNTIME = '''
SUMMARY = "extra"
UNITS_FROM = "moxi_extra.more:declared"
'''

EXTRA_MORE = '''
def declared():
    return {"daemons": {"one": {"argv": ["/bin/true"]}, "bad": {"argv": ["true"]}}}
'''


def test_module_rows_list_each_modules_daemons_and_timers(site):
    site.module("jotter", JOTTER)
    site.module("quiet", 'SUMMARY = "nothing to run"\n')
    found, problems = rows.module_rows()
    assert problems == []
    assert [r.id for r in found] == ["jotter/snapshot", "jotter/sync", "services/alerts"]
    snapshot, sync, _ = found
    assert (snapshot.kind, snapshot.switch, snapshot.doc, snapshot.platforms) == (
        "timer", "snapshot.enabled", "commit a snapshot", None)
    assert (sync.kind, sync.switch, sync.platforms) == ("daemon", None, ("linux",))
    assert sync.form == "module"
    assert (snapshot.every, snapshot.at, snapshot.days) == ("5m", None, None)
    assert (sync.every, sync.at, sync.days) == (None, None, None)
    assert sync.as_dict()["id"] == "jotter/sync"


def test_a_module_timer_keeps_its_declared_times_and_days(site):
    site.module("weekly", 'SUMMARY = "weekly"\nTIMERS = {"report": {"command": '
                '"moxi-weekly-report", "at": ["04:30"], "days": ["mon"], '
                '"switch": "report.enabled"}}\n')
    (_, report), _ = rows.module_rows()
    assert (report.every, report.at, report.days) == (None, ("04:30",), ("mon",))
    assert report.as_dict()["at"] == ["04:30"]


def test_a_module_row_made_without_a_schedule_has_none():
    row = rows.ModuleRow(module="notes", name="sync", kind="daemon", switch=None, doc="",
                         platforms=None)
    assert (row.every, row.at, row.days) == (None, None, None)


def test_module_rows_include_run_time_entries_and_leave_out_rejected_ones(site):
    site.module("extra", RUNTIME)
    site.write("moxi_extra/more.py", EXTRA_MORE)
    found, problems = rows.module_rows()
    assert [r.id for r in found] == ["extra/one", "services/alerts"]
    assert problems == []


def test_a_failing_units_from_keeps_the_static_rows_and_is_a_problem(site):
    site.module("late", BROKEN_FROM)
    site.write("moxi_late/more.py", LATE_MORE)
    found, problems = rows.module_rows()
    assert [r.id for r in found] == ["late/steady", "services/alerts"]
    assert len(problems) == 1 and problems[0][0] == "late"
    assert "the table is gone" in problems[0][1]


def test_services_own_timer_is_a_module_row_and_its_written_rows_are_not(site):
    from services_kit import add, written

    add(**written("web"))
    found, _ = rows.module_rows()
    (alerts,) = [r for r in found if r.module == "services"]
    assert alerts.id == "services/alerts"
    assert (alerts.form, alerts.kind, alerts.switch, alerts.every) == (
        "module", "timer", "alerts.enabled", "15m")
    assert not any(isinstance(r, rows.UserRow) for r in found)
    assert "services/web" not in [r.id for r in found]
    found, _ = rows.module_rows(["services"])
    assert [r.id for r in found] == ["services/alerts"]


def test_own_units_names_services_own_timer_only(site):
    from services_kit import add, written

    add(**written("web"))
    assert rows.own_units() == {"alerts": "timer"}


def test_a_module_that_wont_load_is_skipped(site):
    site.module("bad", "DAEMONS = 3\n")
    site.module("jotter", JOTTER)
    found, problems = rows.module_rows()
    assert {r.module for r in found} == {"jotter", "services"} and problems == []
