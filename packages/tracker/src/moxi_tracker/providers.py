"""Ask a map service for the address at one point and read its answer.

One request is one GET with the point's latitude and longitude, rounded to five
decimals, and the person's key. Nothing here keeps or prints the key or an address it was
sent to: a failure says what kind it was and no more.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib import metadata

from .reports import Position, distance_m

GEOAPIFY = "geoapify"
NOMINATIM = "nominatim"
#: Geoapify's server. The `geoapify` provider speaks to no other.
GEOAPIFY_URL = "https://api.geoapify.com"
GEOAPIFY_CREDIT = "Powered by Geoapify"
OSM_CREDIT = "© OpenStreetMap contributors"
#: How long one request may wait for the service, in seconds.
TIMEOUT_S = 3.0
#: How far around the point Geoapify's second call looks for named places, in metres.
NEARBY_M = 150

#: How an answer's name relates to its address: the answer for the point names the place
#: (`POINT`), a named place nearby has the address's house number and street (`ADDRESS`),
#: the nearest named place has another address (`OTHER`), or several named places share
#: the address (`SEVERAL`, which keeps no name).
POINT = "point"
ADDRESS = "address"
OTHER = "other"
SEVERAL = "several"

_NEARBY_CATEGORIES = ("commercial,catering,accommodation,healthcare,entertainment,leisure,"
                      "education,sport,tourism")
# Nominatim's classes whose name is a road's, an area's or a house's, never a place to be at.
_NOT_PLACES = frozenset({"boundary", "highway", "place"})
_ANSWER_MAX_BYTES = 1 << 20

#: What `call` is: given a server address and the query, it returns the answer's JSON.
#: It raises `Failed` when the service gave no usable answer.
Call = Callable[[str, Mapping[str, str]], object]


class Failed(Exception):
    """The service gave no usable answer. Its words name neither the key nor the address."""


@dataclass(frozen=True)
class Found:
    """What the map says of one point. `address` is None where the map has none there."""

    address: str | None
    credit: str
    name: str | None = None
    relation: str | None = None
    kind: str | None = None
    distance_m: float | None = None


def server(provider: str, url: str) -> str:
    """The server address a key is given for and sent to under these settings."""
    if provider == GEOAPIFY:
        return GEOAPIFY_URL
    if not url:
        raise ValueError("set lookup.url to your server's reverse lookup address")
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
        parts.port  # noqa: B018 -- reading it refuses a port that is no number
    except ValueError:
        raise ValueError("lookup.url is not a server address") from None
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("lookup.url must be a server address without a sign-in or a query")
    if parts.scheme != "https" and not (parts.scheme == "http" and _loopback(host)):
        raise ValueError("lookup.url must start with https://")
    return url


def host(address: str) -> str:
    return urllib.parse.urlsplit(address).hostname or ""


def _loopback(name: str) -> bool:
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Follow nothing, so the key goes to no server but the one it was given for."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get(address: str, query: Mapping[str, str]) -> object:
    """Make the one request and return its JSON."""
    handlers: list = [_NoRedirect()]
    if _loopback(host(address)):
        handlers.append(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(  # noqa: S310 -- `server` admits https and loopback http
        address + "?" + urllib.parse.urlencode(query),
        headers={"Accept": "application/json", "User-Agent": user_agent()},
    )
    try:
        with urllib.request.build_opener(*handlers).open(request, timeout=TIMEOUT_S) as answer_fh:
            body = answer_fh.read(_ANSWER_MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        status = exc.code
        exc.close()
        if status in (401, 403):
            raise Failed("the map service refused the key") from None
        raise Failed(f"the map service answered with status {status}") from None
    except (OSError, http.client.HTTPException, ValueError):
        raise Failed("the map service did not answer") from None
    if len(body) > _ANSWER_MAX_BYTES:
        raise Failed("the map service's answer could not be read")
    try:
        return json.loads(body)
    except ValueError:
        raise Failed("the map service's answer could not be read") from None


def user_agent() -> str:
    try:
        version = metadata.version("moxi-tracker")
    except metadata.PackageNotFoundError:
        version = "0"
    return f"moxi-tracker/{version}"


def look_up(provider: str, address: str, key: str | None, point: Position, *,
            call: Call = get) -> Found:
    """Ask `provider` at `address` what stands at `point`."""
    if provider == GEOAPIFY:
        return _geoapify(call, address, key or "", point)
    return _nominatim(call, address, key, point)


def _unreadable() -> Failed:
    return Failed("the map service's answer could not be read")


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return " ".join(value.split())
    return None


def _number(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _coordinates(point: Position) -> tuple[str, str]:
    return f"{point.lat:.5f}", f"{point.lon:.5f}"


def _without_name(address: str, name: str) -> str:
    prefix = name + ", "
    return address[len(prefix):] if address.startswith(prefix) else address


def _credit(*lines: str | None) -> str:
    kept: list[str] = []
    for line in lines:
        if line and line not in kept:
            kept.append(line)
    return "; ".join(kept)


def _geoapify_source(properties: Mapping) -> str:
    source = properties.get("datasource")
    attribution = _text(source.get("attribution")) if isinstance(source, dict) else None
    return attribution or OSM_CREDIT


def _same_address(first: Mapping, second: Mapping) -> bool:
    numbers = [_text(item.get("housenumber")) for item in (first, second)]
    streets = [_text(item.get("street")) for item in (first, second)]
    return (None not in numbers and None not in streets
            and numbers[0].casefold() == numbers[1].casefold()
            and streets[0].casefold() == streets[1].casefold())


def _geoapify(call: Call, base: str, key: str, point: Position) -> Found:
    lat, lon = _coordinates(point)
    answer = call(base + "/v1/geocode/reverse",
                  {"lat": lat, "lon": lon, "format": "json", "limit": "1", "apiKey": key})
    results = answer.get("results") if isinstance(answer, dict) else None
    if not isinstance(results, list):
        raise _unreadable()
    if not results:
        return Found(None, _credit(GEOAPIFY_CREDIT, OSM_CREDIT))
    first = results[0]
    address = _text(first.get("formatted")) if isinstance(first, dict) else None
    if address is None:
        raise _unreadable()
    source = _geoapify_source(first)
    name = _text(first.get("name")) if first.get("result_type") == "amenity" else None
    if name is not None:
        return Found(_without_name(address, name), _credit(GEOAPIFY_CREDIT, source), name, POINT,
                     _text(first.get("category")) or "amenity", _number(first.get("distance")))

    answer = call(base + "/v2/places", {
        "categories": _NEARBY_CATEGORIES, "conditions": "named",
        "filter": f"circle:{lon},{lat},{NEARBY_M}", "bias": f"proximity:{lon},{lat}",
        "limit": "5", "apiKey": key,
    })
    features = answer.get("features") if isinstance(answer, dict) else None
    if not isinstance(features, list):
        raise _unreadable()
    named = [properties for feature in features if isinstance(feature, dict)
             and isinstance(properties := feature.get("properties"), dict)
             and _text(properties.get("name")) is not None]
    same = [properties for properties in named if _same_address(properties, first)]
    if len(same) > 1:
        return Found(address, _credit(GEOAPIFY_CREDIT, source, _geoapify_source(same[0])),
                     relation=SEVERAL)
    if not named:
        return Found(address, _credit(GEOAPIFY_CREDIT, source))
    chosen = same[0] if same else min(
        named, key=lambda properties: _number(properties.get("distance")) or 0.0)
    kinds = [kind for kind in chosen.get("categories") or () if isinstance(kind, str)] if (
        isinstance(chosen.get("categories"), list)) else []
    return Found(address, _credit(GEOAPIFY_CREDIT, source, _geoapify_source(chosen)),
                 _text(chosen.get("name")), ADDRESS if same else OTHER,
                 max(kinds, key=len, default=None), _number(chosen.get("distance")))


def _nominatim(call: Call, address: str, key: str | None, point: Position) -> Found:
    lat, lon = _coordinates(point)
    query = {"lat": lat, "lon": lon, "format": "jsonv2", "zoom": "18", "layer": "address,poi",
             "addressdetails": "1"}
    if key:
        query["key"] = key
    answer = call(address, query)
    if not isinstance(answer, dict):
        raise _unreadable()
    credit = _text(answer.get("licence")) or OSM_CREDIT
    shown = _text(answer.get("display_name"))
    if shown is None:
        if "error" in answer:
            return Found(None, credit)
        raise _unreadable()
    category = _text(answer.get("category")) or _text(answer.get("class"))
    name = _text(answer.get("name"))
    if name is None or category in _NOT_PLACES:
        return Found(shown, credit)
    kind = ".".join(part for part in (category, _text(answer.get("type"))) if part) or None
    return Found(_without_name(shown, name), credit, name, POINT, kind,
                 _nominatim_distance(answer, Position(float(lat), float(lon))))


def _nominatim_distance(answer: Mapping, point: Position) -> float | None:
    """How far the answer's place is from the point: nothing inside the place's own box,
    else the way to the place's own point. Nominatim itself gives no distance."""
    box = answer.get("boundingbox")
    if isinstance(box, list) and len(box) == 4:
        south, north, west, east = (_number(edge) for edge in box)
        if None not in (south, north, west, east) and (
                south <= point.lat <= north and west <= point.lon <= east):
            return 0.0
    lat, lon = _number(answer.get("lat")), _number(answer.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return distance_m(point, Position(lat, lon))
