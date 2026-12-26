"""An open request in a browser, through a real shell that starts turns' real page server,
on the small install (core, ui and turns). turns' `asks` row, placed alone as Home places
it, counts the session that waits, names it and says what it asks; turns' Home facts say it
waits on you; the Live sessions row gives the request's own time and leads its news with
it. When the request is answered, all of them let it go. Under the gateway the row reads
nothing and reports nothing.

The shell, the stand-in endpoints and the helpers are `panel_kit`'s; the request is opened
and closed on the stand-in endpoint as an ACP host opens and closes one.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect

from fake_harness import FakeHarness
from panel_kit import MARKS, T, cell, harness, key_of, on, open_panel, row, small

pytestmark = MARKS

__all__ = ["small"]

SID = "aaaaaaaa-1111-4111-8111-111111111111"
COMMAND = "git push origin main"

# Places turns' row and facts components in a hidden host, through the client as Home
# places them, and keeps every report each sends.
_PLACE = """async () => {
  const client = await import("/m/ui/client.js");
  window.__rows = [];
  window.__facts = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-home-row", (event) => window.__rows.push(event.detail));
  host.addEventListener("moxi-home-facts", (event) => window.__facts.push(event.detail));
  const row = await client.place(host, "turns", "asks", {});
  const facts = await client.place(host, "turns", "session-facts", {});
  return [row?.localName ?? null, facts?.localName ?? null];
}"""

#: A document marked as the gateway's that loads turns' row alone.
_UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/turns/asks.js"></script></head><body></body></html>"""

_FETCHED = """window.fetched = [];
const fetchAs = window.fetch;
window.fetch = function (input, init) {
  window.fetched.push(new URL(input instanceof Request ? input.url : String(input), location.href).pathname);
  return fetchAs.call(this, input, init);
};"""

_ATTACH_UNDER_GATEWAY = """async () => {
  await customElements.whenDefined("moxi-turns-asks");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-row", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-turns-asks"));
  await new Promise((done) => setTimeout(done, 1500));
  const reads = window.fetched.filter((path) => path.startsWith("/m/turns/api/"));
  return { gateway: gateway(), reports, reads };
}"""


@pytest.fixture
def small_panel(small, turns_env, monkeypatch):
    return on(small, monkeypatch)


def asker(cwd: str) -> FakeHarness:
    """A stand-in harness that offers interactions, as the ACP host does."""
    fake = harness(cwd)
    fake.can = frozenset({*fake.can, "interactions"})
    return fake


def request(opened_at: float, **over) -> dict:
    """A permission request as the ACP host records one."""
    return {"interaction": "req-1", "session_id": SID, "agent_id": None, "kind": "permission",
            "title": f"Execute `{COMMAND}`", "turn_id": None, "opened_at": opened_at,
            "closed_at": None, "how": None, "by": None, "schema": None,
            "options": [{"option": "once", "name": "Allow once", "kind": "allow_once"}],
            "detail": {"kind": "execute", "title": f"{COMMAND}\nand more", "locations": [],
                       "rawInput": {"command": COMMAND}},
            **over}


def test_an_open_request_is_counted_named_and_shown_and_leaves_when_answered(
        small_panel, make_endpoint, ui_contexts):
    ep, _ = make_endpoint(asker("/srv/work/asker"), session_id=SID)
    small_panel.listed({key_of(ep)})
    claim = f"fake/{SID}"
    page = ui_contexts(small_panel.shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda one: asked.append(urlsplit(one.url).path))
    assert page.evaluate(_PLACE) == ["moxi-turns-asks", "moxi-turns-session-facts"]
    page.wait_for_function("() => window.__facts.length > 0")
    assert page.evaluate("() => window.__rows.filter((one) => one !== null)") == []

    opened = time.time()
    ep.interaction_opened(request(opened))
    report = page.wait_for_function(
        "() => { const last = window.__rows.at(-1); return last?.items?.length === 1 ? last : null; }"
    ).json_value()
    assert report["needs"] == 20
    [item] = report["items"]
    assert (item["key"], item["words"], item["href"]) == (
        claim, f"asks: {COMMAND}", f"/m/turns/session/{key_of(ep)}")
    assert item["title"].startswith("asker")
    assert re.fullmatch(f"since {T}", item["detail"]), item
    assert report["parts"] == [{"text": item["title"], "heavy": True},
                               {"text": f" · asks: {COMMAND}"}]
    fact = page.wait_for_function(
        "(key) => (window.__facts.at(-1)?.facts ?? []).find((f) => f.key === key && f.yours) ?? null",
        arg=claim).json_value()
    assert fact["words"] == "waiting on you"
    assert abs(datetime.fromisoformat(fact["since"].replace("Z", "+00:00")).timestamp() - opened) < 0.01
    # Shown a second after it opened, not before: a guard's answer would flash.
    assert time.time() >= opened + 1

    live, root = open_panel(small_panel, ui_contexts)
    one = row(root, key_of(ep))
    expect(cell(one, "state")).to_have_text(re.compile(f"waiting since {T}"))
    expect(cell(one, "news")).to_have_text(f"asks: {COMMAND}")

    ep.interaction_closed(request(opened, closed_at=time.time(), how="selected", by="test"))
    page.wait_for_function("() => window.__rows.at(-1) === null")
    page.wait_for_function(
        "(key) => (window.__facts.at(-1)?.facts ?? []).some((f) => f.key === key && !f.yours)", arg=claim)
    expect(cell(one, "news")).not_to_have_text(re.compile("asks:"))
    turns_asked = {path for path in asked if path.startswith("/m/turns/")}
    assert turns_asked <= {"/m/turns/asks.js", "/m/turns/session-facts.js", "/m/turns/api/sessions",
                           "/m/turns/api/interactions"}, asked
    live.close()


def test_under_gateway_the_row_reads_nothing_and_reports_nothing(small_panel, ui_contexts):
    context = ui_contexts(small_panel.shell)
    context.add_init_script(_FETCHED)
    page = context.pages[0]
    page.route("**/m/ui/under-gateway", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=_UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(_ATTACH_UNDER_GATEWAY) == {"gateway": True, "reports": [], "reads": []}
