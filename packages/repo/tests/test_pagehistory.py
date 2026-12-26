"""Hook history is cut into the page server's days, and reading it leaves it alone."""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from moxi_dev.testing import time_settings

from moxi_repo import _history, api, pagehandlers, pagehistory, projects

PIECE = "repo/commit-rules"
OTHER = "repo/commit-proof"
SPEC = "notes/snapshot"
REASONS = {PIECE: {"tags": "a tag is in the commit message"}}


def stamp(text: str) -> float:
    return datetime.fromisoformat(f"2026-12-{text}Z").timestamp()


def refused(at: float, **fields) -> dict:
    return {"at": at, "piece": PIECE, "event": "commit-msg", "ended": "refused", **fields}


def store(common_dir, day: str, *records: dict, full: bool = False):
    path = _history.history_dir(common_dir) / f"2026-12-{day}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = b"".join(json.dumps(record).encode() + b"\n" for record in records)
    if full:
        data = data.ljust(_history.FULL_BYTES + 1, b" ") + b"\n"
    path.write_bytes(data)
    return path


def reader(tmp_path, zone: str, now: str) -> pagehistory.History:
    time_settings(zone, "24-hour")
    return pagehistory.History(str(tmp_path), pagehistory.Calendar(stamp(now)), REASONS)


def test_todays_counts_cover_every_record_and_fold_the_words_a_person_reads(tmp_path):
    history = reader(tmp_path, "UTC", "06T23:00")
    spec = stamp("06T14:00")
    later = stamp("06T15:00")
    store(tmp_path, "06", refused(spec, committer=SPEC, event="pre-commit", line="same line"),
          refused(later, committer=SPEC, line="same line", reason="tags"),
          refused(later - 60, ended="broke", error="ValueError"),
          refused(spec, piece=OTHER), refused(spec, file="src/site.py", reason="tags"),
          refused(spec - 60, reason="there-is-no-declaration"))
    today = history.today()
    assert today["counts"] == [
        {"piece": PIECE, "committer": SPEC, "refused": 2, "broke": 0,
         "refused_at": [later, spec], "broke_at": []},
        {"piece": PIECE, "committer": None, "refused": 2, "broke": 1,
         "refused_at": [spec, spec - 60], "broke_at": [later - 60]},
        {"piece": OTHER, "committer": None, "refused": 1, "broke": 0,
         "refused_at": [spec], "broke_at": []},
    ]
    assert [entry["count"] for entry in today["entries"]] == [2, 1, 1, 1, 1]
    assert today["entries"][0]["at"] == later
    assert today["entries"][0]["line"] == "same line"
    assert today["entries"][1]["error"] == "ValueError"
    known = today["entries"][3]
    assert (known["file"], known["reason"]) == ("src/site.py", REASONS[PIECE]["tags"])
    assert today["entries"][4]["reason"] is None
    assert today["full_at"] is None and not today["more"] and not today["earlier"]


@pytest.mark.parametrize(("zone", "now", "local_day", "start", "touching_last", "outside"), [
    ("Pacific/Guam", "05T20:00", "2026-12-06", "05T14:00", "06T13:59", "05T13:59"),
    ("America/Los_Angeles", "06T02:00", "2026-12-05", "05T08:00", "06T07:59", "05T07:59"),
])
def test_utc_files_are_cut_at_the_page_servers_day(tmp_path, zone, now, local_day, start,
                                             touching_last, outside):
    history = reader(tmp_path, zone, now)
    store(tmp_path, "05", refused(stamp(outside)), refused(stamp(start)))
    store(tmp_path, "06", refused(stamp(touching_last), line="other UTC file"))
    today = history.today()
    assert history.calendar.days[0] == local_day
    assert today["counts"][0]["refused_at"] == [stamp(touching_last), stamp(start)]
    assert today["earlier"]
    assert [d["entries"][0]["at"] for d in history.earlier()["days"]] == [stamp(outside)]


def test_both_full_files_touch_today_and_the_later_fill_time_stands(tmp_path):
    history = reader(tmp_path, "Pacific/Guam", "06T10:00")
    first, later = stamp("05T17:00"), stamp("06T03:00")
    store(tmp_path, "05", refused(first), full=True)
    store(tmp_path, "06", refused(later, ended="broke"), full=True)
    today = history.today()
    assert today["full_at"] == later
    assert today["counts"][0]["refused"] == today["counts"][0]["broke"] == 1
    assert today["earlier"]
    [earlier] = history.earlier()["days"]
    assert earlier == {"day": "2026-12-05", "entries": [], "full_at": first}


@pytest.mark.parametrize(("zone", "now", "day", "fill", "empty"), [
    ("UTC", "06T22:00", "06", "06T08:00", None),
    ("Pacific/Guam", "05T18:00", "05", "05T13:10", "2026-12-06"),
    ("America/Los_Angeles", "06T18:00", "06", "06T07:10", "2026-12-06"),
])
def test_a_full_file_marks_its_local_day_even_without_any_kept_record_for_it(
        tmp_path, zone, now, day, fill, empty):
    history = reader(tmp_path, zone, now)
    at = stamp(fill)
    store(tmp_path, day, refused(at), full=True)
    today = history.today()
    assert today["full_at"] == at
    assert bool(today["entries"]) is (empty is None)
    assert today["earlier"] is (empty is not None)


def test_earlier_days_fold_within_each_day_and_stop_at_day_thirty(tmp_path):
    history = reader(tmp_path, "UTC", "31T23:00")
    for day in ("01", "02", "29", "30", "31"):
        store(tmp_path, day, refused(stamp(f"{day}T12:00")), refused(stamp(f"{day}T13:00")))
    past = history.earlier()
    assert [day["day"] for day in past["days"]] == ["2026-12-30", "2026-12-29", "2026-12-02"]
    assert [day["entries"][0]["count"] for day in past["days"]] == [2, 2, 2]
    assert not past["more"]


def test_the_reads_limit_folded_lines_but_keep_the_whole_count(tmp_path):
    history = reader(tmp_path, "UTC", "06T23:00")
    for day, count in [("03", 200), ("04", 600), ("05", 500), ("06", 105)]:
        first = stamp(f"{day}T08:00")
        store(tmp_path, day, refused(first - 1, line=f"line {count - 1}"), *(
            refused(first + n, line=f"line {n}") for n in range(count)))
    today = history.today()
    assert len(today["entries"]) == 100 and today["more"]
    assert today["entries"][0]["count"] == 2
    assert today["entries"][-1]["line"] == "line 5"
    assert today["counts"][0]["refused"] == 106
    past = history.earlier()
    assert [len(day["entries"]) for day in past["days"]] == [500, 500]
    assert past["days"][-1]["entries"][-1]["line"] == "line 100"
    assert past["more"]


def test_unreadable_history_is_null_and_the_other_repo_still_shows(tmp_path, monkeypatch):
    at = stamp("06T13:00")
    time_settings("UTC", "24-hour")
    unreadable = _history.history_dir(tmp_path) / "2026-12-06.jsonl"
    unreadable.mkdir(parents=True)
    quiet = tmp_path / "quiet"
    listed = [{"root": str(root), "common_dir": str(root), "events": {}, "problems": [], "pieces": []}
              for root in (tmp_path, quiet)]
    monkeypatch.setattr(api, "status", lambda *, with_rules: listed)
    monkeypatch.setattr(projects, "api", lambda: None)
    result = pagehandlers.gather(at)
    assert result["state"] == "up"
    left, right = result["repos"]
    assert left["root"] == str(tmp_path) and left["history"] is None
    assert right["root"] == str(quiet)
    assert right["history"] == {"counts": [], "entries": [], "earlier": False,
                                "full_at": None, "more": False}
    assert unreadable.is_dir() and not quiet.exists()
