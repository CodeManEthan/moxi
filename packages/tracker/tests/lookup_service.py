"""A stand-in map service on this machine, and a stop for the lookup to ask about."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from moxi_tracker import reports, store

STAND_IN_KEY = "stand-in-key"
STOP = reports.Position(20.05, 10.05)
OSM = "© OpenStreetMap contributors"


def amenity(name="Corner Market", distance=0, **more):
    return {"results": [{
        "name": name, "result_type": "amenity", "category": "commercial.supermarket",
        "formatted": f"{name}, 12 Main Street, Sample Town", "housenumber": "12",
        "street": "Main Street", "distance": distance,
        "datasource": {"attribution": OSM}, **more,
    }]}


def bare_address():
    return {"results": [{
        "result_type": "building", "formatted": "12 Main Street, Sample Town",
        "housenumber": "12", "street": "Main Street", "distance": 4,
        "datasource": {"attribution": "© OpenAddresses contributors"},
    }]}


def nearby(*places):
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {
            "name": name, "housenumber": number, "street": street, "distance": distance,
            "categories": ["commercial", "commercial.supermarket"],
            "datasource": {"attribution": OSM}}}
        for name, number, street, distance in places]}


class Service:
    """Answers each request from `answers`, a list of (status, body) served in order
    with the last one repeated, and keeps what it was asked."""

    def __init__(self):
        self.requests = []
        self.answers = [(200, amenity())]
        self.delay_s = 0.0
        self.released = threading.Event()
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 -- http.server's name
                parts = urlsplit(self.path)
                query = {key: value[0] for key, value in parse_qs(parts.query).items()}
                index = len(service.requests)
                service.requests.append((parts.path, query, dict(self.headers)))
                service.released.wait(service.delay_s)
                status, body = service.answers[min(index, len(service.answers) - 1)]
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                if status in (301, 302):
                    self.send_header("Location", f"http://127.0.0.1:{service.port}/elsewhere")
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def close(self):
        self.released.set()
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=10)


def add_stop(*, driving=False, driving_at=None, first_at=1000, second_at=1130, accuracy_m=10,
             first=STOP, second=STOP):
    """A named place far off, a word on driving, and two fixes at a place with no name."""
    with store.changing() as conn:
        store.add_place(conn, reports.Place("station", reports.Position(20, 10), 120))
    rows = [] if driving is None else [
        reports.Report(first_at if driving_at is None else driving_at, driving=driving)]
    rows += [reports.Report(first_at, lat=first.lat, lon=first.lon, accuracy_m=accuracy_m),
             reports.Report(second_at, lat=second.lat, lon=second.lon, accuracy_m=accuracy_m)]
    store.add_reports(rows, sender="by hand", arrived=second_at, keep_days=0)
