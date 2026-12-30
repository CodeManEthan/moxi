"""The report sequence and times decide facts without a clock or a store."""

import pytest

from moxi_tracker import answers, reports

LIMITS = {
    "accuracy_max_m": 200,
    "asleep_stale_after_s": 43200,
    "driving_end_s": 180,
    "driving_speed_mps": 7,
    "driving_stale_after_s": 1800,
    "place_stale_after_s": 1800,
}
PLACES = {
    "cabin": reports.Place("cabin", reports.Position(10, 10), 150),
    "station": reports.Place("station", reports.Position(10, 10.01), 150),
    "workshop": reports.Place("workshop"),
}


def fix(at, lon=10, *, accuracy_m=10, **fields):
    return reports.Report(at, lat=10, lon=lon, accuracy_m=accuracy_m, **fields)


def replay(*readings):
    stored = [reports.StoredReport(index, "test", 1000, report)
              for index, report in enumerate(readings, 1)]
    return answers.replay(stored, PLACES, LIMITS)


@pytest.mark.parametrize("reading, place, confirmed, doubted", [
    (fix(120, 10.01, accuracy_m=201), "cabin", 100, False),
    (fix(120, 10.01), "cabin", 100, True),
    (fix(120, 10.00135), "cabin", 100, False),
    (fix(120), "cabin", 120, False),
    (reports.Report(120, asleep=True), "cabin", 100, False),
])
def test_a_reading_only_confirms_what_it_says(reading, place, confirmed, doubted):
    result = replay(reports.Report(100, event="at", place="cabin"), reading)
    fact = result.facts["place"]
    assert (fact.value, fact.confirmed, fact.doubted) == (place, confirmed, doubted)
    assert answers.stale(fact, 1800, now=122) is doubted


def test_nothing_breaks_no_run_and_history_uses_the_completion_time():
    result = replay(fix(150, 10.01), reports.Report(120, asleep=True), fix(110, 10.01),
                    reports.Report(100, event="at", place="cabin"), fix(130, accuracy_m=300))
    place = result.facts["place"]
    assert (place.value, place.since, place.changed, place.confirmed) == ("station", 110, 150, 150)
    assert [(change.name, change.fact.changed) for change in result.changes] == [
        ("place", 100), ("asleep", 120), ("place", 150),
    ]


def test_a_confirmation_clears_doubt_and_breaks_the_opposing_run():
    result = replay(fix(100), fix(110), fix(120, 10.01), fix(130), fix(140, 10.01))
    place = result.facts["place"]
    assert (place.value, place.since, place.confirmed, place.doubted) == ("cabin", 100, 130, True)


def test_an_events_only_place_ages_until_an_event_or_two_fixes_inside_a_place():
    entered = reports.Report(100, event="enter", place="workshop")
    far = fix(120, 10.1)
    farther = fix(140, 10.2)
    place = replay(entered, far, farther).facts["place"]
    assert (place.value, place.confirmed, place.doubted) == ("workshop", 100, False)
    assert answers.stale(place, 1800, now=1901)
    result = replay(entered, far, farther, reports.Report(160, event="leave", place="workshop"))
    assert result.facts["place"].value is answers.Location.ELSEWHERE
    result = replay(entered, far, farther, fix(160), fix(180))
    assert result.facts["place"].value == "cabin"


@pytest.mark.parametrize("readings", [
    (fix(100), fix(110, 10.01), fix(120)),
    (fix(100), fix(110, 10.01, speed_mps=12)),
    (fix(100, speed_mps=12), fix(401, speed_mps=12)),
    (fix(100, 10, accuracy_m=200), fix(110, 10.00137, accuracy_m=200),
     fix(120, 10, accuracy_m=200)),
    (fix(100, speed_mps=12, accuracy_m=201), fix(110, speed_mps=12)),
])
def test_shared_distant_or_uncertain_samples_do_not_start_driving(readings):
    assert replay(*readings).facts["driving"] is None


def test_independent_fast_samples_with_a_missing_reading_start_driving():
    result = replay(fix(100), fix(110, 10.01), reports.Report(120, asleep=False),
                    fix(130, 10.02), fix(140, 10.03))
    driving = result.facts["driving"]
    assert (driving.value, driving.since, driving.changed) == (True, 110, 140)


def test_driving_ends_after_independent_slow_samples_span_the_limit():
    started = reports.Report(100, driving=True)
    first = fix(110, speed_mps=0)
    next_report = fix(280, speed_mps=0)
    fact = replay(started, first, next_report).facts["driving"]
    assert (fact.value, fact.confirmed, fact.doubted) == (True, 100, True)
    fact = replay(started, first, next_report, fix(290, speed_mps=0)).facts["driving"]
    assert (fact.value, fact.since, fact.changed, fact.confirmed) == (False, 110, 290, 290)


def test_a_lone_disagreement_does_not_end_driving_and_a_fast_word_confirms_it():
    result = replay(reports.Report(100, driving=True), fix(130, speed_mps=0))
    fact = result.facts["driving"]
    assert fact.doubted and fact.value is True
    confirmed = replay(reports.Report(100, driving=True), fix(130, speed_mps=0),
                       reports.Report(140, driving=True)).facts["driving"]
    assert not confirmed.doubted and confirmed.confirmed == 140 and confirmed.since == 100


def test_sleep_uses_only_words_and_each_fact_keeps_its_own_age():
    result = replay(reports.Report(100, asleep=True, driving=False, event="at", place="cabin"),
                    reports.Report(200, driving=False), fix(300))
    expected = {"place": 300, "driving": 400, "asleep": 500}
    for name, fact in result.facts.items():
        assert fact.since == 100
        assert answers.age_s(fact, now=600) == expected[name]
        limit_s = LIMITS[f"{name}_stale_after_s"]
        assert not answers.stale(fact, limit_s, now=fact.confirmed + limit_s)
        assert answers.stale(fact, limit_s, now=fact.confirmed + limit_s + 1)


def test_a_report_too_far_ahead_is_never_used():
    future = reports.StoredReport(1, "test", 100, reports.Report(401, asleep=True))
    boundary = reports.StoredReport(2, "test", 100, reports.Report(400, driving=False))
    result = answers.replay([future, boundary], PLACES, LIMITS, until=900)
    assert result.facts["asleep"] is None
    assert result.facts["driving"].value is False
