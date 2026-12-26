"""An open request in a browser, through a real shell that starts turns' real page server,
with the desk's tools installed. Home counts the session that waits, names it
and says what it asks in the list. turns' Home facts say it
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

import pytest
from playwright.sync_api import expect

from fake_harness import FakeHarness
from panel_kit import MARKS, T, cell, full, harness, key_of, on, open_panel, row, small

pytestmark = MARKS

__all__ = ["full", "small"]

SID = "aaaaaaaa-1111-4111-8111-111111111111"
COMMAND = "git push origin main"

# Keeps the reports Home's session facts component sends.
_KEEP_FACTS = """(() => {
  window.__facts = [];
  window.addEventListener("moxi-home-facts", (event) => {
    if (event.composedPath()[0].localName === "moxi-turns-session-facts") window.__facts.push(event.detail);
  }, true);
})()"""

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


@pytest.fixture
def desk_panel(full, turns_env, monkeypatch):
    return on(full, monkeypatch)


def asker(cwd: str) -> FakeHarness:
    """A stand-in harness that keeps and answers interactions, as the ACP host does."""
    fake = harness(cwd, answer_interaction=lambda interaction, answer, by: False)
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
        desk_panel, make_endpoint, ui_contexts):
    ep, _ = make_endpoint(asker("/srv/work/asker"), session_id=SID)
    other, working = make_endpoint(harness("/srv/work/other", name="opencode"), session_id=SID)
    working.start_turn()
    desk_panel.listed({key_of(ep), key_of(other)})
    claim = f"fake/{SID}"
    other_claim = f"opencode/{SID}"
    page = ui_contexts(desk_panel.shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.add_init_script(_KEEP_FACTS)
    page.goto("/m/ui/")
    home = page.locator("moxi-ui-home-count")
    needs = home.get_by_role("button", name=re.compile(r"^\d+ needs? you$"))
    expect(home.get_by_role("heading", name="Home")).to_be_visible()
    page.wait_for_function("() => window.__facts.length > 0")
    expect(needs).to_have_count(0)

    opened = time.time()
    ep.interaction_opened(request(opened))
    expect(needs).to_have_text("1 needs you")
    needs.click()
    items = home.get_by_test_id("needs").locator(".item")
    expect(items).to_have_count(1)
    expect(items.locator(".title")).to_have_text(re.compile(r"^asker\b"))
    expect(items.locator(".words")).to_have_text(f"asks: {COMMAND}")
    detail = items.locator(".detail")
    expect(detail).to_be_visible()
    expect(detail).to_have_text(re.compile(f"^since {T}$"))
    expect(items.get_by_role("link", name="Open")).to_have_attribute(
        "href", f"/m/sessions/{claim}")
    facts = page.wait_for_function(
        "key => window.__facts.at(-1)?.facts?.some(f => f.key === key && f.yours)"
        " ? window.__facts.at(-1).facts : null", arg=claim).json_value()
    [fact] = [fact for fact in facts if fact["key"] == claim]
    [other_fact] = [fact for fact in facts if fact["key"] == other_claim]
    assert fact["words"] == "waiting on you"
    assert other_fact["words"] == "working" and not other_fact.get("yours")
    assert abs(datetime.fromisoformat(fact["since"].replace("Z", "+00:00")).timestamp() - opened) < 0.01
    # Shown a second after it opened, not before: a guard's answer would flash.
    assert time.time() >= opened + 1

    live, root = open_panel(desk_panel, ui_contexts, launches=[])
    one = row(root, key_of(ep))
    expect(cell(one, "state")).to_have_text(re.compile(f"waiting since {T}"))
    expect(cell(one, "news")).to_have_text(f"asks: {COMMAND}")
    other_row = row(root, key_of(other))
    expect(cell(other_row, "state")).to_contain_text("working")
    expect(cell(other_row, "news")).not_to_contain_text(COMMAND)

    ep.interaction_closed(request(opened, closed_at=time.time(), how="selected", by="test"))
    expect(needs).to_have_count(0)
    expect(home.get_by_test_id("needs")).to_have_count(0)
    page.wait_for_function(
        "(key) => (window.__facts.at(-1)?.facts ?? []).some((f) => f.key === key && !f.yours)", arg=claim)
    expect(cell(one, "state")).not_to_contain_text("waiting")
    expect(cell(one, "news")).not_to_have_text(re.compile("asks:"))
    live.close()


def test_under_gateway_the_row_reads_nothing_and_reports_nothing(small_panel, ui_contexts):
    context = ui_contexts(small_panel.shell)
    context.add_init_script(_FETCHED)
    page = context.pages[0]
    page.route("**/m/ui/under-gateway", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=_UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(_ATTACH_UNDER_GATEWAY) == {"gateway": True, "reports": [], "reads": []}
