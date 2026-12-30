"""What each provider is asked and how its answer is read."""

import pytest
from lookup_service import OSM, STOP, amenity, bare_address, nearby

from moxi_tracker import providers


def asked(*answers):
    calls = []

    def call(address, query):
        calls.append((address, dict(query)))
        return answers[len(calls) - 1]
    return call, calls


def test_geoapify_sends_the_rounded_point_and_the_key_and_nothing_else():
    call, calls = asked(amenity(distance=3))
    found = providers.look_up("geoapify", "https://maps.example.com", "stand-in",
                              providers.Position(20.0500049, -10.1234567), call=call)
    assert calls == [("https://maps.example.com/v1/geocode/reverse", {
        "lat": "20.05000", "lon": "-10.12346", "format": "json", "limit": "1",
        "apiKey": "stand-in",
    })]
    assert found == providers.Found(
        "12 Main Street, Sample Town", f"Powered by Geoapify; {OSM}", "Corner Market",
        providers.POINT, "commercial.supermarket", 3.0)


@pytest.mark.parametrize(("places", "relation", "name", "distance"), [
    ([("Corner Market", "12", "main street", 55)], providers.ADDRESS, "Corner Market", 55),
    ([("Far Cafe", "40", "Main Street", 90), ("Side Shop", "3", "Side Road", 60)],
     providers.OTHER, "Side Shop", 60),
    ([("Shop One", "12", "Main Street", 20), ("Shop Two", "12", "Main Street", 30)],
     providers.SEVERAL, None, None),
    ([("Shop One", "12", "Main Street", 20), ("Far Cafe", "40", "Main Street", 5)],
     providers.ADDRESS, "Shop One", 20),
    ([], None, None, None),
])
def test_geoapify_asks_for_named_places_nearby_when_the_address_has_no_name(
    places, relation, name, distance,
):
    call, calls = asked(bare_address(), nearby(*places))
    found = providers.look_up("geoapify", "https://maps.example.com", "stand-in", STOP, call=call)
    address, query = calls[1]
    assert address == "https://maps.example.com/v2/places"
    assert query["filter"] == "circle:10.05000,20.05000,150"
    assert query["bias"] == "proximity:10.05000,20.05000"
    assert query["conditions"] == "named" and query["apiKey"] == "stand-in"
    assert set(query) == {"categories", "conditions", "filter", "bias", "limit", "apiKey"}
    assert (found.address, found.relation, found.name, found.distance_m) == (
        "12 Main Street, Sample Town", relation, name, distance)
    assert found.credit.startswith("Powered by Geoapify; © OpenAddresses contributors")
    assert (OSM in found.credit) == bool(places)


def test_a_street_or_a_town_is_no_place_to_be_at():
    street = amenity(name="Main Street", result_type="street")
    call, calls = asked(street, nearby())
    found = providers.look_up("geoapify", "https://maps.example.com", "stand-in", STOP, call=call)
    assert found.name is None and len(calls) == 2
    road = {"name": "Main Street", "category": "highway", "type": "residential",
            "display_name": "Main Street, Sample Town"}
    call, _ = asked(road)
    found = providers.look_up("nominatim", "https://maps.example.com/reverse", None, STOP, call=call)
    assert (found.address, found.name) == ("Main Street, Sample Town", None)


def test_geoapify_with_no_result_has_no_address():
    call, calls = asked({"results": []})
    found = providers.look_up("geoapify", "https://maps.example.com", "stand-in", STOP, call=call)
    assert found.address is None and found.credit and len(calls) == 1


@pytest.mark.parametrize("answers", [
    ([],), ({"results": {}},), ({"results": [{"name": "Corner Market"}]},),
    (bare_address(), {"features": None}),
])
def test_an_answer_of_another_shape_is_a_failure(answers):
    call, _ = asked(*answers)
    with pytest.raises(providers.Failed, match="could not be read"):
        providers.look_up("geoapify", "https://maps.example.com", "stand-in", STOP, call=call)


def test_nominatim_sends_the_key_only_when_there_is_one_and_measures_the_place():
    answer = {
        "name": "Corner Market", "category": "shop", "type": "supermarket",
        "display_name": "Corner Market, 12, Main Street, Sample Town",
        "lat": "20.0504", "lon": "10.05", "boundingbox": ["20.0503", "20.0505", "10.0499", "10.0501"],
        "licence": "Data © OpenStreetMap contributors, ODbL 1.0.",
    }
    call, calls = asked(answer, {**answer, "boundingbox": ["20.04", "20.06", "10.04", "10.06"]},
                        {"error": "Unable to geocode"})
    found = providers.look_up("nominatim", "https://maps.example.com/reverse", None, STOP, call=call)
    assert calls == [("https://maps.example.com/reverse", {
        "lat": "20.05000", "lon": "10.05000", "format": "jsonv2", "zoom": "18",
        "layer": "address,poi", "addressdetails": "1",
    })]
    assert (found.address, found.name, found.relation, found.kind) == (
        "12, Main Street, Sample Town", "Corner Market", providers.POINT, "shop.supermarket")
    assert found.distance_m == pytest.approx(44.5, abs=1)
    assert found.credit == "Data © OpenStreetMap contributors, ODbL 1.0."
    inside = providers.look_up("nominatim", "https://maps.example.com/reverse", "stand-in", STOP,
                               call=call)
    assert calls[1][1]["key"] == "stand-in" and inside.distance_m == 0
    nothing = providers.look_up("nominatim", "https://maps.example.com/reverse", None, STOP,
                                call=call)
    assert nothing.address is None and nothing.credit == OSM


@pytest.mark.parametrize(("url", "words"), [
    ("", "set lookup.url"),
    ("http://maps.example.com/reverse", "https://"),
    ("ftp://maps.example.com/reverse", "https://"),
    ("https://name" + ":" + "word@maps.example.com/reverse", "without a sign-in"),
    ("https://maps.example.com/reverse?key=word", "without a sign-in"),
    ("https://maps.example.com:port/reverse", "not a server address"),
    ("https:///reverse", "without a sign-in"),
])
def test_a_server_address_that_could_carry_the_key_in_the_clear_is_refused(url, words):
    with pytest.raises(ValueError, match=words):
        providers.server("nominatim", url)


def test_the_server_a_key_is_given_for():
    assert providers.server("geoapify", "https://ignored.example.com") == "https://api.geoapify.com"
    for url in ("https://maps.example.com/v1/reverse", "http://127.0.0.1:8080/reverse",
                "http://localhost/reverse", "http://[::1]:8080/reverse"):
        assert providers.server("nominatim", url) == url
    assert providers.host("https://maps.example.com/v1/reverse") == "maps.example.com"
