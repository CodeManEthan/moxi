"""The address lookup through the command, against a stand-in map service."""

import getpass
import json
from types import SimpleNamespace

import pytest
from lookup_service import OSM, STAND_IN_KEY, STOP, add_stop, amenity, bare_address, nearby
from test_removal import Approvals

from moxi import modules, terminal
from moxi_tracker import answers, cli, lookup, providers, removal, reports, store

CREDIT = f"Powered by Geoapify; {OSM}"


def place_now(capsys, *args):
    assert cli.main(["now", "--json", *args]) == 0
    out, err = capsys.readouterr()
    assert STAND_IN_KEY not in out + err
    return json.loads(out)["place"]


def kept_answers():
    with store.reading() as conn:
        return lookup.read_answers(conn)


def test_a_stop_gets_its_address_its_place_and_the_credit_and_the_answer_is_used_again(
    looking, capsys,
):
    add_stop()
    place = place_now(capsys, "--address")
    assert place["address"] == {
        "text": "12 Main Street, Sample Town", "name": "Corner Market", "word": "at",
        "kind": "commercial.supermarket", "looked_up": 1200, "age_s": 0,
        "provider": "geoapify", "credit": CREDIT,
    }
    assert "lat" not in place and "no_address" not in place
    (path, query, headers), = looking.requests
    assert path == "/v1/geocode/reverse"
    assert query == {"lat": "20.05000", "lon": "10.05000", "format": "json", "limit": "1",
                     "apiKey": STAND_IN_KEY}
    assert headers["User-Agent"].startswith("moxi-tracker/")
    assert not {"Authorization", "Cookie", "Referer"} & set(headers)

    assert cli.main(["now", "--address"]) == 0
    out = capsys.readouterr().out
    assert "place     elsewhere: at Corner Market, 12 Main Street, Sample Town, since " in out
    assert f"\n          address looked up 0m ago; {CREDIT}\n" in out
    assert STAND_IN_KEY not in out
    assert len(looking.requests) == 1

    answer, = kept_answers()
    assert (answer.position, answer.accuracy_m, answer.looked_up) == (STOP, 10, 1200)
    assert cli.main(["lookup", "list", "--json"]) == 0
    row, = json.loads(capsys.readouterr().out)
    assert row == {"id": answer.answer_id, "looked_up": 1200, "provider": "geoapify",
                   "address": "12 Main Street, Sample Town", "name": "Corner Market",
                   "relation": "point", "kind": "commercial.supermarket", "distance_m": 0,
                   "accuracy_m": 10, "credit": CREDIT}
    assert cli.main(["lookup", "list", "--coordinates"]) == 0
    assert "Corner Market, 12 Main Street, Sample Town (20.05, 10.05)" in capsys.readouterr().out


def test_plain_now_gives_no_address_and_says_how_to_get_it(looking, capsys):
    add_stop()
    place = place_now(capsys)
    assert "address" not in place and "no_address" not in place
    assert cli.main(["now"]) == 0
    out = capsys.readouterr().out
    assert "elsewhere, " in out and "\n          --address gives its address\n" in out
    for args in (["now", "--coordinates"], ["history"], ["history", "--address"],
                 ["report", "list"], ["place", "list"], ["status"], ["lookup", "list"],
                 ["add", "--asleep", "no"]):
        assert cli.main(args) == 0
    assert "Main Street" not in capsys.readouterr().out
    assert looking.requests == [] and kept_answers() == []


def test_nothing_is_sent_while_the_lookup_is_off(looking, settle, capsys):
    add_stop()
    settle("lookup.enabled", "false")
    place = place_now(capsys, "--address")
    assert place["no_address"] == "the address lookup is off" and "address" not in place
    assert cli.main(["now"]) == 0
    assert "--address" not in capsys.readouterr().out
    assert cli.main(["history", "--address", "--lookup", "--json"]) == 0
    row, = (row for row in json.loads(capsys.readouterr().out) if row["fact"] == "place")
    assert row["no_address"] == "the address lookup is off"
    assert looking.requests == []


@pytest.mark.parametrize(("stop", "clock", "why"), [
    ({"driving": True, "driving_at": 1140}, 1200, "driving"),
    ({"driving": True}, 1200, "driving unknown"),
    ({"driving": None}, 1200, "driving unknown"),
    ({"first_at": -1000}, 1200, "driving unknown"),
    ({}, 3000, "the place is last known"),
    ({"second_at": 1100}, 1200, "no second fix yet"),
    ({"first": reports.Position(20.052, 10.05)}, 1200, "still moving"),
])
def test_nothing_is_sent_for_a_fix_that_shows_no_stop(looking, monkeypatch, capsys, stop, clock, why):
    monkeypatch.setattr(lookup.time, "time", lambda: clock)
    add_stop(**stop)
    place = place_now(capsys, "--address")
    assert place["value"] == "elsewhere"
    assert place["no_address"] == why and "address" not in place
    assert cli.main(["now", "--address"]) == 0
    assert f"\n          no address: {why}\n" in capsys.readouterr().out
    assert looking.requests == []


def test_nothing_is_sent_at_a_named_place_or_for_a_fix_inside_one(looking, capsys):
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station", reports.Position(20, 10), 120))
    store.add_reports([
        reports.Report(1000, driving=False),
        reports.Report(1000, lat=20, lon=10, accuracy_m=10),
        reports.Report(1130, lat=20, lon=10, accuracy_m=10),
    ], sender="by hand", arrived=1130, keep_days=0)
    place = place_now(capsys, "--address")
    assert place["value"] == "station" and "no_address" not in place and "address" not in place
    store.add_reports([reports.Report(1150, event="leave", place="station")],
                      sender="by hand", arrived=1150, keep_days=0)
    place = place_now(capsys, "--address")
    assert place["value"] == "elsewhere"
    assert place["no_address"] == "the newest fix is not clear of a named place"
    assert looking.requests == []


def test_an_old_fix_after_a_word_is_never_looked_up(looking, monkeypatch, capsys):
    add_stop()
    store.add_reports([reports.Report(1150, event="at", place="yard"),
                       reports.Report(1160, event="leave", place="yard")],
                      sender="by hand", arrived=1160, keep_days=0)
    assert place_now(capsys, "--address")["no_address"] == "no fix since this place began"
    limits = {"place_stale_after_s": 1800, "driving_stale_after_s": 1800, "lookup.stop_s": 120}
    place = answers.Fact(answers.Location.ELSEWHERE, 1000, 1000, 4000)
    driving = answers.Fact(False, 1000, 1000, 4000)  # noqa: FBT003 -- the fact's value
    early = answers.Fix(1, 1000, STOP, 10)
    old = answers.Fix(2, 1130, STOP, 10)
    assert lookup.judge(old, [early], place, driving, [], limits, now=4000) == "the newest fix is too old"
    assert lookup.judge(old, [early], place, driving, [], limits, now=1200) is None
    assert lookup.judge(None, [], place, driving, [], limits, now=4000) == "no usable fix"
    assert looking.requests == []


@pytest.mark.parametrize(("status", "body", "why"), [
    (500, {}, "the map service answered with status 500"),
    (401, {"error": "no"}, "the map service refused the key"),
    (302, {}, "the map service answered with status 302"),
    (200, b"not json", "the map service's answer could not be read"),
])
def test_a_failed_call_leaves_the_place_as_without_the_lookup_and_pauses(
    looking, monkeypatch, capsys, status, body, why,
):
    add_stop()
    looking.answers = [(status, body)]
    place = place_now(capsys, "--address")
    assert place["no_address"] == why and "address" not in place
    assert (place["nearest_place"], place["value"]) == ("station", "elsewhere")
    assert cli.main(["now", "--address"]) == 0
    out = capsys.readouterr().out
    assert "elsewhere, " in out and " m from station" in out
    assert "\n          no address: a lookup failed less than 10 minutes ago\n" in out
    assert len(looking.requests) == 1 and kept_answers() == []

    looking.answers = [(200, amenity())]
    monkeypatch.setattr(lookup.time, "time", lambda: 1799)
    assert place_now(capsys, "--address")["no_address"] == "a lookup failed less than 10 minutes ago"
    assert len(looking.requests) == 1
    monkeypatch.setattr(lookup.time, "time", lambda: 1801)
    assert place_now(capsys, "--address")["address"]["name"] == "Corner Market"
    assert len(looking.requests) == 2


@pytest.mark.parametrize(("provider", "bodies", "failures"), [
    pytest.param("geoapify", [{}], [(1,)], id="no-results-list"),
    pytest.param("geoapify", [{"results": [{}]}], [(1,)], id="no-formatted-address"),
    pytest.param("geoapify", [bare_address(), {}], [(0,), (1,)], id="no-features-list"),
    pytest.param("nominatim", [{}], [(1,)], id="no-display-name-or-error"),
])
def test_a_wrong_shaped_answer_marks_its_own_call_failed_and_pauses(
    looking, settle, monkeypatch, capsys, provider, bodies, failures,
):
    add_stop()
    if provider == "nominatim":
        settle("lookup.provider", provider)
        settle("lookup.url", looking.url + "/reverse")
        lookup.keep_key(provider, looking.url + "/reverse", STAND_IN_KEY, now=1200)
    looking.answers = [(200, body) for body in bodies]

    place = place_now(capsys, "--address")
    assert place["no_address"] == "the map service's answer could not be read"
    assert "address" not in place and kept_answers() == []
    with store.reading() as conn:
        assert conn.execute("SELECT failed FROM lookup_calls ORDER BY id").fetchall() == failures

    monkeypatch.setattr(lookup.time, "time", lambda: 1799)
    assert place_now(capsys, "--address")["no_address"] == "a lookup failed less than 10 minutes ago"
    assert len(looking.requests) == len(bodies)


def test_a_service_that_does_not_answer_in_time_is_a_failed_call(looking, monkeypatch, capsys):
    add_stop()
    monkeypatch.setattr(providers, "TIMEOUT_S", 0.2)
    looking.delay_s = 1.5
    assert place_now(capsys, "--address")["no_address"] == "the map service did not answer"
    assert len(looking.requests) == 1 and kept_answers() == []


def test_every_call_counts_toward_the_daily_limit_and_waits_its_turn(looking, settle, capsys):
    add_stop()
    looking.answers = [(200, bare_address()), (200, bare_address()),
                       (200, nearby(("Corner Market", "12", "Main Street", 55)))]
    settle("lookup.daily_max", 1)
    place = place_now(capsys, "--address")
    assert place["no_address"] == "the daily limit of 1 lookups is reached"
    assert [path for path, _, _ in looking.requests] == ["/v1/geocode/reverse"]
    assert place_now(capsys, "--address")["no_address"] == "the daily limit of 1 lookups is reached"
    assert len(looking.requests) == 1 and kept_answers() == []

    settle("lookup.daily_max", 3)
    place = place_now(capsys, "--address")
    assert place.get("no_address") is None
    assert place["address"]["word"] == "at" and place["address"]["name"] == "Corner Market"
    assert place["address"]["credit"] == f"Powered by Geoapify; © OpenAddresses contributors; {OSM}"
    assert [path for path, _, _ in looking.requests] == [
        "/v1/geocode/reverse", "/v1/geocode/reverse", "/v2/places"]
    # The clock stands still here, so each call's turn is a second after the last one's.
    assert looking.waits == [1.0, 2.0]
    with store.reading() as conn:
        assert conn.execute("SELECT at, failed FROM lookup_calls ORDER BY id").fetchall() == [
            (1200, 0), (1201, 0), (1202, 0)]


def test_calls_older_than_a_day_no_longer_count(looking, settle, monkeypatch, capsys):
    add_stop()
    settle("lookup.daily_max", 1)
    with store.changing() as conn:
        conn.execute("INSERT INTO lookup_calls (at, failed) VALUES (?, 1)", (1200 - 86401,))
    assert place_now(capsys, "--address")["address"]["name"] == "Corner Market"


@pytest.mark.parametrize(("accuracy_m", "places", "word", "line"), [
    (10, [("Corner Market", "12", "Main Street", 55)], "at",
     "elsewhere: at Corner Market, 12 Main Street, Sample Town, since"),
    (80, [("Corner Market", "12", "Main Street", 55)], "near",
     "elsewhere: 12 Main Street, Sample Town, near Corner Market (55 m), since"),
    (10, [("Side Shop", "3", "Side Road", 20)], "near",
     "elsewhere: 12 Main Street, Sample Town, near Side Shop (20 m), since"),
    (10, [("Shop One", "12", "Main Street", 5), ("Shop Two", "12", "Main Street", 9)], "several",
     "elsewhere: 12 Main Street, Sample Town, one of several places there, since"),
    (10, [], None, "elsewhere: 12 Main Street, Sample Town, since"),
])
def test_a_name_is_at_only_for_a_good_fix_at_its_address(
    looking, capsys, accuracy_m, places, word, line,
):
    add_stop(accuracy_m=accuracy_m)
    looking.answers = [(200, bare_address()), (200, nearby(*places))]
    assert place_now(capsys, "--address")["address"]["word"] == word
    assert cli.main(["now", "--address"]) == 0
    assert line in capsys.readouterr().out
    assert len(looking.requests) == 2


@pytest.mark.parametrize(("accuracy_m", "distance", "word"), [
    (50, 25, "at"), (51, 25, "near"), (50, 26, "near"), (10, None, "near"),
])
def test_a_name_from_the_first_answer_is_at_only_within_its_bounds(
    looking, capsys, accuracy_m, distance, word,
):
    add_stop(accuracy_m=accuracy_m)
    looking.answers = [(200, amenity(distance=distance))]
    address = place_now(capsys, "--address")["address"]
    assert address["word"] == word
    assert address.get("distance_m") == (None if word == "at" else distance)


def test_a_stored_answer_serves_a_fix_within_30_m_and_its_word_is_worked_out_again():
    found = providers.Found("12 Main Street", CREDIT, "Corner Market", providers.POINT, None, 5.0)
    answer = lookup.Stored(1, STOP, 10, 1000, "geoapify", found)
    close = answers.Fix(1, 2000, reports.Position(STOP.lat + 0.00015, STOP.lon), 10)
    further = answers.Fix(2, 2000, reports.Position(STOP.lat + 0.00025, STOP.lon), 10)
    beyond = answers.Fix(3, 2000, reports.Position(STOP.lat + 0.0003, STOP.lon), 10)
    poor = answers.Fix(4, 2000, STOP, 60)
    assert lookup.fitting([answer], close, now=2000) is answer
    assert lookup.fitting([answer], further, now=2000) is answer
    assert lookup.fitting([answer], beyond, now=2000) is None
    assert lookup.describe(answer, close, now=2000)["word"] == "at"
    there = lookup.describe(answer, further, now=2000)
    assert (there["word"], there["distance_m"]) == ("near", 33)
    assert lookup.describe(answer, poor, now=2000)["word"] == "near"

    day = 86400
    nameless = lookup.Stored(2, STOP, 10, 1000, "geoapify", providers.Found("12 Main Street", CREDIT))
    assert lookup.fitting([answer], close, now=1000 + 180 * day) is answer
    assert lookup.fitting([answer], close, now=1001 + 180 * day) is None
    assert lookup.fitting([nameless], close, now=1000 + 30 * day) is nameless
    assert lookup.fitting([nameless], close, now=1001 + 30 * day) is None
    assert lookup.fitting([nameless], close) is nameless
    newer = lookup.Stored(3, STOP, 10, 1500, "geoapify", found)
    assert lookup.fitting([newer, answer, nameless], close, now=2000) is newer


def test_a_place_the_map_has_no_address_for_is_stored_and_said(looking, capsys):
    add_stop()
    looking.answers = [(200, {"results": []})]
    place = place_now(capsys, "--address")
    assert place["address"]["text"] is None and place["address"]["word"] is None
    assert cli.main(["now", "--address"]) == 0
    out = capsys.readouterr().out
    assert " m from station" in out and "no address: the map has none here (looked up 0m ago" in out
    assert len(looking.requests) == 1


def test_history_gives_each_stop_its_stored_address_and_looks_up_only_when_told(looking, capsys):
    add_stop()
    store.add_reports([
        reports.Report(1400, lat=20.15, lon=10.05, accuracy_m=10),
        reports.Report(1530, lat=20.15, lon=10.05, accuracy_m=10),
        reports.Report(1600, lat=20.15, lon=10.05, accuracy_m=10),
        reports.Report(2000, lat=20, lon=10, accuracy_m=10),
        reports.Report(2010, lat=20, lon=10, accuracy_m=10),
        reports.Report(3000, lat=20.2, lon=10.2, accuracy_m=10),
        reports.Report(3010, lat=20.2, lon=10.2, accuracy_m=10),
    ], sender="by hand", arrived=3010, keep_days=0)

    def places(*args):
        assert cli.main(["history", "--json", *args]) == 0
        return [row for row in json.loads(capsys.readouterr().out) if row["fact"] == "place"]

    stay, station, passing = places("--address")
    assert stay["stops"] == [
        {"since": 1130, "until": 1130, "no_address": "not looked up. Add --lookup"},
        {"since": 1530, "until": 1600, "no_address": "not looked up. Add --lookup"},
    ]
    assert "stops" not in station and passing["stops"] == []
    assert looking.requests == []
    assert cli.main(["history", "--lookup"]) == 2
    assert "--lookup needs --address" in capsys.readouterr().err
    assert looking.requests == []

    stay, station, passing = places("--address", "--lookup")
    assert [(stop["address"]["word"], stop["address"]["name"]) for stop in stay["stops"]] == [
        ("at", "Corner Market")] * 2
    assert [query["lat"] for _, query, _ in looking.requests] == ["20.05000", "20.15000"]
    assert looking.waits == [1.0]
    assert places("--address")[0]["stops"][1]["address"]["credit"] == CREDIT
    assert "stops" not in places()[0]
    assert cli.main(["history", "--address", "--lookup"]) == 0
    out = capsys.readouterr().out
    assert ": at Corner Market, 12 Main Street, Sample Town\n" in out
    assert f"\n      address looked up 0m ago; {CREDIT}\n" in out
    assert out.count("    stop ") == 2 and len(looking.requests) == 2
    assert cli.main(["history", "--address", "--until", "1200", "--json"]) == 0
    stay, = json.loads(capsys.readouterr().out)[1:]
    assert len(stay["stops"]) == 1


def test_history_stops_asking_after_a_call_that_fails(looking, capsys):
    rows = [reports.Report(1000, driving=False)]
    for index in range(3):
        lat = 20.05 + index / 10
        rows += [reports.Report(1000 + index * 400, lat=lat, lon=10.05, accuracy_m=10),
                 reports.Report(1130 + index * 400, lat=lat, lon=10.05, accuracy_m=10)]
    store.add_reports(rows, sender="by hand", arrived=2000, keep_days=0)
    looking.answers = [(200, amenity()), (500, {})]
    assert cli.main(["history", "--address", "--lookup", "--json"]) == 0
    stay, = (row for row in json.loads(capsys.readouterr().out) if row["fact"] == "place")
    first, second, third = stay["stops"]
    assert first["address"]["name"] == "Corner Market"
    assert second["no_address"] == third["no_address"] == "the map service answered with status 500"
    assert len(looking.requests) == 2
    assert cli.main(["history", "--address", "--lookup"]) == 0
    out = capsys.readouterr().out
    assert "\n      no address: a lookup failed less than 10 minutes ago\n" in out
    assert len(looking.requests) == 2


def test_one_history_call_asks_about_a_bounded_number_of_stops(looking, monkeypatch, capsys):
    monkeypatch.setattr(lookup, "HISTORY_MAX", 2)
    rows = [reports.Report(1000, driving=False)]
    for index in range(3):
        lat = 20.05 + index / 10
        rows += [reports.Report(1000 + index * 400, lat=lat, lon=10.05, accuracy_m=10),
                 reports.Report(1130 + index * 400, lat=lat, lon=10.05, accuracy_m=10)]
    store.add_reports(rows, sender="by hand", arrived=2000, keep_days=0)
    assert cli.main(["history", "--address", "--lookup", "--json"]) == 0
    stay, = (row for row in json.loads(capsys.readouterr().out) if row["fact"] == "place")
    assert [("address" in stop) for stop in stay["stops"]] == [True, True, False]
    assert stay["stops"][2]["no_address"] == "not looked up. One call looks up 2 stops"
    assert len(looking.requests) == 2


def test_the_key_is_typed_by_the_person_present_and_never_shown(service, settle, monkeypatch, capsys):
    prompts = []

    def typed(prompt):
        prompts.append(prompt)
        return f" {STAND_IN_KEY}\n"

    monkeypatch.setattr(getpass, "getpass", typed)
    for stamp in (None, "on"):
        if stamp:
            monkeypatch.setenv("MOXI_TRACKER_ACCESS", stamp)
        for args in (["lookup", "key"], ["lookup", "key", "--none"], ["lookup", "key", "--remove"]):
            assert cli.main(args) == 3
            out, err = capsys.readouterr()
            line, = err.splitlines()
            assert out == "" and "own terminal: moxi tracker lookup key" in line
    monkeypatch.delenv("MOXI_TRACKER_ACCESS")
    assert prompts == [] and not store.store_path().exists()

    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    with pytest.raises(SystemExit):
        cli.main(["lookup", "key", STAND_IN_KEY])
    assert cli.main(["lookup", "key", "--none"]) == 2
    capsys.readouterr()
    assert cli.main(["lookup", "key"]) == 0
    out, err = capsys.readouterr()
    assert out == "Kept the key for geoapify at 127.0.0.1\n" and err == ""
    assert prompts == ["Key for geoapify at 127.0.0.1 (not shown): "]
    with store.reading() as conn:
        key = lookup.read_key(conn)
    assert (key.provider, key.server, key.secret) == ("geoapify", service.url, STAND_IN_KEY)
    assert STAND_IN_KEY not in repr(key)
    for args in (["status"], ["status", "--json"], ["lookup", "list"], ["now", "--address"]):
        assert cli.main(args) == 0
    out, err = capsys.readouterr()
    assert STAND_IN_KEY not in out + err
    assert cli.main(["lookup", "key", "--remove"]) == 0
    assert cli.main(["lookup", "key", "--remove"]) == 0
    assert capsys.readouterr().out == "Removed the lookup's key\nNo key was stored\n"
    with store.reading() as conn:
        assert lookup.read_key(conn) is None


@pytest.mark.parametrize("typed", ["", "   ", "two words", "line\nbreak", "bell\a"])
def test_a_key_that_is_no_single_word_is_not_kept(service, monkeypatch, capsys, typed):
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: typed)
    assert cli.main(["lookup", "key"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "Nothing was kept" in err
    assert not store.store_path().exists()


def test_a_terminal_that_would_show_the_key_gets_none(service, monkeypatch, capsys):
    import warnings

    def shown(prompt):
        warnings.warn("echo", getpass.GetPassWarning, stacklevel=1)
        return STAND_IN_KEY

    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    monkeypatch.setattr(getpass, "getpass", shown)
    assert cli.main(["lookup", "key"]) == 2
    assert "cannot take a key without showing it" in capsys.readouterr().err
    assert not store.store_path().exists()


def test_a_key_goes_only_to_the_provider_and_server_it_was_given_for(looking, settle, capsys):
    add_stop()
    settle("lookup.provider", "nominatim")
    why = "run moxi tracker lookup key at your own terminal to give the lookup its key"
    assert place_now(capsys, "--address")["no_address"] == "set lookup.url to your server's reverse lookup address"
    settle("lookup.url", looking.url + "/reverse")
    assert place_now(capsys, "--address")["no_address"] == why
    settle("lookup.url", "http://maps.example.com/reverse")
    assert place_now(capsys, "--address")["no_address"] == "lookup.url must start with https://"
    settle("lookup.provider", "geoapify")
    with store.changing() as conn:
        conn.execute("UPDATE lookup_key SET server = 'https://api.geoapify.com'")
    assert place_now(capsys, "--address")["no_address"] == why
    assert cli.main(["now", "--address"]) == 0
    assert f"\n          no address: {why}\n" in capsys.readouterr().out
    assert looking.requests == []


def test_the_nominatim_provider_asks_the_persons_server_with_or_without_a_key(
    looking, settle, monkeypatch, capsys,
):
    add_stop()
    settle("lookup.provider", "nominatim")
    settle("lookup.url", looking.url + "/v1/reverse")
    looking.answers = [(200, {
        "name": "Corner Market", "category": "shop", "type": "supermarket",
        "display_name": "Corner Market, 12, Main Street, Sample Town",
        "lat": "20.05", "lon": "10.05", "licence": "Data © OpenStreetMap contributors",
    })]
    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    assert cli.main(["lookup", "key", "--none"]) == 0
    assert capsys.readouterr().out == "Recorded that nominatim at 127.0.0.1 needs no key\n"
    address = place_now(capsys, "--address")["address"]
    assert (address["word"], address["name"], address["text"], address["credit"]) == (
        "at", "Corner Market", "12, Main Street, Sample Town", "Data © OpenStreetMap contributors")
    (path, query, _), = looking.requests
    assert path == "/v1/reverse"
    assert query == {"lat": "20.05000", "lon": "10.05000", "format": "jsonv2", "zoom": "18",
                     "layer": "address,poi", "addressdetails": "1"}

    assert cli.main(["lookup", "remove", "--all"]) == 0
    monkeypatch.setattr(getpass, "getpass", lambda prompt: STAND_IN_KEY)
    assert cli.main(["lookup", "key"]) == 0
    capsys.readouterr()
    assert place_now(capsys, "--address")["address"]["name"] == "Corner Market"
    assert looking.requests[1][1]["key"] == STAND_IN_KEY


def test_lookup_removal_without_an_id_selects_all_stored_addresses():
    store.add_reports([reports.Report(1100)], sender="by hand", arrived=1100, keep_days=0)
    found = providers.Found("3 Side Road", CREDIT)
    answer = lookup._keep_answer(answers.Fix(9, 1100, STOP, 10), "geoapify", found, now=1100)
    change = removal.Removal(("lookup", "remove", "--all"), is_lookup=True)
    with store.changing() as conn:
        row, = change.rows(conn)
        assert row[0] == answer.answer_id
        assert change.apply(conn) == 1
        assert len(store.read_reports(conn)) == 1
    assert kept_answers() == []


def test_only_the_person_or_their_exact_yes_removes_stored_addresses(looking, monkeypatch, capsys):
    add_stop()
    place_now(capsys, "--address")
    found = providers.Found("3 Side Road", CREDIT)
    second = lookup._keep_answer(answers.Fix(9, 1100, reports.Position(21, 11), 10), "geoapify",
                                 found, now=1100)
    for args in (["lookup", "remove", "--all"], ["lookup", "remove", str(second.answer_id)]):
        assert cli.main(args) == 3
        line, = capsys.readouterr().err.splitlines()
        assert "run at your own terminal: moxi tracker lookup remove" in line
    with pytest.raises(SystemExit):
        cli.main(["lookup", "remove"])
    capsys.readouterr()

    api = Approvals()
    with monkeypatch.context() as agent:
        agent.setenv("MOXI_TRACKER_ACCESS", "on")
        agent.setattr(modules, "load", lambda *args, **kwargs: SimpleNamespace(ok=True, api=api))
        assert cli.main(["lookup", "remove", str(second.answer_id)]) == 75
        assert api.question.startswith("Remove 1 Tracker stored address? ")
        assert "approval to remove 1 stored address." in capsys.readouterr().err
        assert cli.main(["lookup", "remove", "--all"]) == 75
        assert api.question.startswith("Remove 2 Tracker stored addresses? ")
        assert "approval to remove 2 stored addresses." in capsys.readouterr().err
        api.allowed = True
        assert cli.main(["lookup", "remove", str(second.answer_id), "--request", "request-a"]) == 3
        capsys.readouterr()
        assert len(kept_answers()) == 2
        assert cli.main(["lookup", "remove", "--all", "--request", "request-a"]) == 0
        assert kept_answers() == []
        capsys.readouterr()
    lookup._keep_answer(answers.Fix(9, 1100, STOP, 10), "geoapify", found, now=1100)
    second = lookup._keep_answer(answers.Fix(9, 1100, reports.Position(21, 11), 10), "geoapify",
                                 found, now=1100)

    monkeypatch.setattr(terminal, "person", lambda **kwargs: True)
    assert cli.main(["report", "remove", "--all"]) == 0
    assert len(kept_answers()) == 2
    assert cli.main(["lookup", "remove", str(second.answer_id), "--json"]) == 0
    assert cli.main(["lookup", "remove", "--all"]) == 0
    assert capsys.readouterr().out.splitlines()[1:] == ['{"removed": 1}', "Removed 1 stored address"]
    assert kept_answers() == []
    assert cli.main(["lookup", "list"]) == 0
    assert capsys.readouterr().out == "No stored addresses\n"
