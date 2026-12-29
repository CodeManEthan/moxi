"""The command shows each fact, its changes and the rows that support it."""

import json

import pytest

from moxi import terminal
from moxi_tracker import cli, reports, store


def test_now_has_independent_times_and_coordinates_on_request(monkeypatch, capsys):
    monkeypatch.setattr(cli.time, "time", lambda: 1900)
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station", reports.Position(20, 10), 120))
    store.add_reports([
        reports.Report(35, driving=False),
        reports.Report(100, lat=20, lon=10, accuracy_m=100),
        reports.Report(120, lat=20, lon=10, accuracy_m=100),
        reports.Report(200, asleep=True),
        reports.Report(250, lat=21, lon=12, accuracy_m=10),
    ], sender="by hand", arrived=1900, keep_days=0)
    assert cli.main(["now", "--json"]) == 0
    facts = json.loads(capsys.readouterr().out)
    assert facts["place"] == {
        "value": "station", "kind": "named", "registered": True, "since": 100, "confirmed": 120,
        "age_s": 1780, "stale": True, "doubted": True,
    }
    assert facts["driving"]["age_s"] == 1865 and facts["driving"]["stale"]
    assert facts["asleep"]["age_s"] == 1700 and not facts["asleep"]["stale"]
    assert cli.main(["now", "--coordinates", "--json"]) == 0
    place = json.loads(capsys.readouterr().out)["place"]
    assert (place["lat"], place["lon"]) == (20, 10)
    assert cli.main(["now"]) == 0
    text = capsys.readouterr().out
    assert "last known: station" in text and "a later report disagrees" in text
    assert "last known: no" in text and "yes, since" in text


def test_elsewhere_names_the_nearest_place_and_an_unknown_event_keeps_its_name(capsys):
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station", reports.Position(20, 10), 120))
    store.add_reports([
        reports.Report(100, lat=20, lon=10.01, accuracy_m=10),
        reports.Report(120, lat=20, lon=10.01, accuracy_m=10),
    ], sender="by hand", arrived=130, keep_days=0)
    assert cli.main(["now", "--json"]) == 0
    place = json.loads(capsys.readouterr().out)["place"]
    assert place["value"] == "elsewhere" and place["nearest_place"] == "station"
    assert place["distance_m"] == pytest.approx(1045, abs=1)
    store.add_reports([reports.Report(130, event="enter", place="arcade")],
                      sender="by hand", arrived=130, keep_days=0)
    assert cli.main(["now", "--json"]) == 0
    place = json.loads(capsys.readouterr().out)["place"]
    assert place["value"] == "arcade" and not place["registered"]


def test_history_uses_completion_time_and_removal_replays_the_remaining_reports(monkeypatch, capsys):
    monkeypatch.setattr(terminal, "person", lambda: True)
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station", reports.Position(20, 10), 120))
    late_id, early_id = store.add_reports([
        reports.Report(120, lat=20, lon=10, accuracy_m=100),
        reports.Report(100, lat=20, lon=10, accuracy_m=100),
    ], sender="by hand", arrived=130, keep_days=0)
    args = ["history", "--since", "110", "--until", "120", "--json"]
    assert cli.main(args) == 0
    change, = json.loads(capsys.readouterr().out)
    assert (change["fact"], change["value"], change["at"], change["since"]) == (
        "place", "station", 120, 100,
    )
    assert cli.main(["report", "remove", str(early_id), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {"removed": 1}
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["report", "list", "--json"]) == 0
    report, = json.loads(capsys.readouterr().out)
    assert report["id"] == late_id and report["sender"] == "by hand"


def test_report_list_retains_future_rows_and_respects_coordinate_flag(capsys):
    store.add_reports([reports.Report(420, lat=20, lon=10, accuracy_m=10)],
                      sender="sample-agent", arrived=100, keep_days=0)
    assert cli.main(["report", "list", "--since", "420", "--json"]) == 0
    row, = json.loads(capsys.readouterr().out)
    assert row == {"id": 1, "sender": "sample-agent", "arrived": 100, "too_far_ahead": True,
                   "at": 420, "accuracy_m": 10}
    assert cli.main(["report", "list", "--coordinates", "--json"]) == 0
    row, = json.loads(capsys.readouterr().out)
    assert (row["lat"], row["lon"]) == (20, 10)
    assert cli.main(["report", "list"]) == 0
    assert "too far ahead on arrival" in capsys.readouterr().out


def test_empty_reads_leave_the_store_absent(capsys):
    for args in (["now"], ["history"], ["place", "list"], ["report", "list"], ["status"]):
        assert cli.main(args) == 0
        assert capsys.readouterr().out
        assert not store.store_path().exists()
