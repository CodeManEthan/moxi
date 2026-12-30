"""The command validates, attributes and stores phone reports and places."""

import io
import json

import pytest

from moxi_tracker import cli, reports, store


def test_add_accepts_options_and_corrects_a_place(monkeypatch, capsys):
    monkeypatch.setattr(cli.time, "time", lambda: 500)
    assert cli.main(["add", "--place", "station", "--driving", "no", "--asleep", "yes"]) == 0
    assert capsys.readouterr().out == "Added reports 1\n"
    with store.reading() as conn:
        saved, = store.read_reports(conn)
    assert (saved.sender, saved.arrived) == ("by hand", 500)
    assert saved.report == reports.Report(500, place="station", event="at", driving=False,
                                          asleep=True)


def test_add_accepts_owntracks_and_keeps_named_sender_and_arrival(monkeypatch):
    monkeypatch.setenv("MOXI_TRACKER_ACCESS", "on")
    monkeypatch.setenv("MOXI_COMMS_NAME", "sample-agent")
    monkeypatch.setattr(cli.time, "time", lambda: 1000)
    raw = [
        {"_type": "status"},
        {"_type": "transition", "event": "enter", "desc": "station", "tst": 800},
        {"_type": "location", "tst": 700, "lat": 20, "lon": 10, "acc": 30, "vel": 36},
        {"at": 1400, "asleep": True},
    ]
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(json.dumps(raw)))
    assert cli.main(["add"]) == 0
    with store.reading() as conn:
        location, transition, future = store.read_reports(conn)
    assert location.report == reports.Report(700, lat=20, lon=10, accuracy_m=30, speed_mps=10)
    assert transition.report == reports.Report(800, event="enter", place="station")
    assert all(saved.sender == "sample-agent" and saved.arrived == 1000
               for saved in (location, transition, future))
    assert future.too_far_ahead


@pytest.mark.parametrize("bad", [
    {"at": 12, "speed_mps": 4},
    {"at": True},
    {"at": 12, "lat": 100, "lon": 2, "accuracy_m": 20},
    {"at": 12, "lat": 4, "lon": 2, "accuracy_m": -1},
    {"at": 12, "event": "leave"},
    {"at": 12, "driving": "false"},
    {"at": float("inf")},
])
def test_invalid_batch_stores_nothing(monkeypatch, capsys, bad):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO(json.dumps([{"at": 5}, bad])))
    assert cli.main(["add"]) == 2
    assert capsys.readouterr().err.startswith("moxi tracker add: ")
    assert not store.store_path().exists()


def test_nonreport_owntracks_messages_leave_the_store_absent(monkeypatch):
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO('{"_type": "lwt"}'))
    assert cli.main(["add"]) == 0
    assert not store.store_path().exists()


def test_three_ways_to_name_a_place_and_here_skips_unusable_fixes(monkeypatch, capsys):
    monkeypatch.setattr(cli.time, "time", lambda: 1000)
    assert cli.main(["place", "add", "cabin", "--lat", "10", "--lon", "20",
                     "--radius-m", "100"]) == 0
    assert cli.main(["place", "add", "workshop"]) == 0
    assert cli.main(["add", "--at", "900", "--lat", "8", "--lon", "9", "--accuracy-m", "50"]) == 0
    assert cli.main(["add", "--at", "910", "--lat", "3", "--lon", "4", "--accuracy-m", "201"]) == 0
    assert cli.main(["add", "--at", "1301", "--lat", "6", "--lon", "7", "--accuracy-m", "3"]) == 0
    assert cli.main(["place", "add", "station", "--here"]) == 0
    with store.reading() as conn:
        assert store.read_places(conn) == {
            "cabin": reports.Place("cabin", reports.Position(10, 20), 100),
            "station": reports.Place("station", reports.Position(8, 9), 150),
            "workshop": reports.Place("workshop"),
        }
    capsys.readouterr()
    assert cli.main(["place", "list"]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "cabin (100 m radius)", "station (150 m radius)", "workshop (events only)",
    ]


def test_retention_runs_on_arrival_at_most_once_a_day():
    day_s = 86400
    with_original = store.add_reports([reports.Report(0)], sender="by hand",
                                      arrived=4 * day_s, keep_days=0)
    _, = store.add_reports([reports.Report(day_s)], sender="by hand",
                           arrived=4 * day_s, keep_days=2)
    late = store.add_reports([reports.Report(day_s)], sender="by hand",
                             arrived=4 * day_s + 60, keep_days=2)
    assert with_original == [1]
    with store.reading() as conn:
        kept, = store.read_reports(conn)
    assert kept.report_id == late[0]
    current = store.add_reports([reports.Report(5 * day_s)], sender="by hand",
                                arrived=5 * day_s, keep_days=2)
    with store.reading() as conn:
        kept, = store.read_reports(conn)
    assert kept.report_id == current[0]
