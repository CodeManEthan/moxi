"""tunnel's record read by the page with its three answers, and ui's gateway keeping its
address when tunnel's read raises, over records a newer tunnel wrote.

tunnel and ui are optional modules of the connector, so the test reaches them as the code
does: tunnel through `moxi.modules.load`, its record at the path tunnel keeps it, and ui's
gateway by its module name."""

from __future__ import annotations

import importlib
import json
from types import SimpleNamespace

import pytest

from moxi import modules
from moxi.paths import Layout
from moxi_connector import uipagehandlers

ID = "0" * 32
KNOWN = {"reach": "public", "provider": "tailscale", "form": "http", "host": "box.ts.net",
         "port": 443, "target": 9100, "state": "on", "generation": 3, "from": None,
         "displaced": None, "detail": None, "applied_at": None}


#: tunnel's record, as tunnel names it.
RECORD = ("tunnel", "applied.json")


def write(data: object) -> None:
    assert modules.load("tunnel", interface=2).ok
    path = Layout(RECORD[0]).state_dir() / RECORD[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data))


def current(entries: dict) -> dict:
    return {"format": 1, "id": ID, "last_generation": 3, "warned_ct": [],
            "cloudflared_started": None, "retired": [], "entries": entries}


#: Records that hold `connector/mcp` and `ui/gateway` as a newer tunnel wrote them, or
#: that can't be read.
RAISES = {
    "damaged": "{not json",
    "newer-entry": current({"connector/mcp": {**KNOWN, "form": "quic"},
                            "ui/gateway": {**KNOWN, "form": "quic"}}),
    "newer-format-another-key": {"format": 2, "id": ID, "targets": {
        "connector/mcp": KNOWN, "ui/gateway": KNOWN}},
    "newer-format-a-list": {"format": 2, "id": ID, "entries": [
        {"name": "connector/mcp", **KNOWN}, {"name": "ui/gateway", **KNOWN}]},
}


@pytest.mark.parametrize("state", ["on", "applying", "removing"])
def test_an_entry_in_each_state_is_the_entry(state):
    write(current({"connector/mcp": {**KNOWN, "state": state}}))
    got = uipagehandlers.tunnel_read()
    assert (got.host, got.state) == ("box.ts.net", state)


def test_a_newer_format_with_its_entries_as_we_know_them_gives_the_entry():
    write({"format": 2, "id": ID, "entries": {"connector/mcp": KNOWN}})
    assert uipagehandlers.tunnel_read().host == "box.ts.net"


def test_no_file_and_no_entry_are_none():
    assert uipagehandlers.tunnel_read() == uipagehandlers.NONE
    write(current({"ui/gateway": KNOWN}))
    assert uipagehandlers.tunnel_read() == uipagehandlers.NONE


@pytest.mark.parametrize("name", list(RAISES))
def test_a_record_it_cant_read_is_unreadable_never_none(name):
    write(RAISES[name])
    assert uipagehandlers.tunnel_read() == uipagehandlers.UNREADABLE


def test_no_tunnel_is_none_and_one_that_doesnt_load_is_unreadable(monkeypatch):
    for state, answer in ((modules.ABSENT, uipagehandlers.NONE),
                          (modules.BROKEN, uipagehandlers.UNREADABLE)):
        monkeypatch.setattr(modules, "load", lambda name, interface=None, s=state:
                            SimpleNamespace(state=s, api=None, reason="x"))
        assert uipagehandlers.tunnel_read() == answer


@pytest.mark.parametrize("name", list(RAISES))
def test_uis_gateway_keeps_its_address_on_each_raise(name):
    address = importlib.import_module("moxi_ui.gateway.address")
    listener = importlib.import_module("moxi_ui.gateway.listener")

    write(current({"ui/gateway": KNOWN}))
    read = listener.read_tunnel()
    built = address.step(None, read.address)
    assert built.build and built.kept is not None
    write(RAISES[name])
    read = listener.read_tunnel()
    assert read.address == address.REFUSED and read.reason
    kept = address.step(built.kept, read.address)
    assert (kept.row, kept.kept, kept.ends, kept.build) == ("refused", built.kept, False,
                                                            False)
