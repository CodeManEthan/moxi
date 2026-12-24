"""services' page approving a waiting row in a browser, on the desk: a shell whose services
page server acts on a fake supervisor (`browser_kit.fake_site`), with the person mark
stood in for and taken away per test (`browser_kit.unmarked`).

Without the mark the opened row says why it can't approve and offers no Approve, the
server refuses an approve sent anyway, and Turn on asks for an approval, so the row reads
waiting. With the mark the opened row shows the block it is asked, whole, with Approve and
Decline; a press sends the request's id and the digest drawn, ends that request, and
Approve turns nothing on. A press whose digest moved is refused, and the row is drawn
again with Approve on what it shows now.
"""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import expect

from browser_kit import MARKS, acted, fake_site, get, python, seed, session, unmarked, written

WAIT_MS = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS
press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = MARKS

#: Three of the operator's timers, each off: one for each test, so they run in any order.
NAMES = ("nightly", "weekly", "monthly")
UNITS = {"written": {name: {"kind": "timer", "enabled": False} for name in NAMES}}
#: The page's words for a page without the mark, as services' page server refuses it.
NO_MARK = ("This page was signed in from a run that isn't the operator's own terminal. "
           "Approving, declining and turning a timer on need a page opened with "
           "`moxi ui open` there.")
APPROVED_OFF = "Approved. That turns nothing on: Turn on turns it on."

_LEDGER = """\
import json, sys
from moxi_services import store

ledger = store.read_ledger()
waiting = ledger.waiting(sys.argv[1])
ended = ledger.request(sys.argv[2]) if len(sys.argv) > 2 else None
print(json.dumps({"waiting": None if waiting is None else waiting.id,
                  "end": None if ended is None else ended.end_reason}))
"""


@pytest.fixture(scope="module")
def approving(ui_shells, tmp_path_factory):
    """The shell, its three timers seeded off, and the fake site's base, where the mark is
    taken away."""
    base = tmp_path_factory.mktemp("units")
    shell = ui_shells(site=[str(fake_site(base, UNITS))])
    seed(shell, *(written(name, kind="timer", every="1h", argv=["/usr/bin/true", f"{name}-run"],
                          enabled=False) for name in NAMES))
    return shell, base


@pytest.fixture
def desk(approving, ui_contexts):
    _, base = approving
    unmarked(base, gone=False)
    yield ui_contexts(approving[0]).pages[0]
    unmarked(base, gone=False)


def panel_of(page):
    page.goto("/m/services/")
    panel = page.locator("#moxi-panel > moxi-services-page")
    expect(panel.locator('section[data-part="list"]')).to_have_attribute("data-state", "up")
    return panel


def item(panel, name: str):
    return panel.locator(f'.item[data-id="services/{name}"]')


def opened(panel, name: str):
    """Opens the row `name` and waits for its own read: its foot is drawn once it answers."""
    found = item(panel, name)
    press(found.get_by_role("button", name=f"Open {name}", exact=True))
    part = found.locator('[data-part="opened"]')
    expect(part.locator('[data-part="foot"]')).to_be_visible()
    return part


def closed(panel, name: str) -> None:
    press(item(panel, name).get_by_role("button", name=f"Close {name}", exact=True))
    expect(item(panel, name).locator('[data-part="opened"]')).to_have_count(0)


def posts_to(page, path: str) -> list:
    """Every POST the page makes to services' `path`, as it is made."""
    found: list = []
    page.on("request", lambda request: found.append(request) if request.method == "POST"
            and request.url.endswith(f"/m/services/{path}") else None)
    return found


def ledger(shell, ident: str, request: str | None = None) -> dict:
    """The row's waiting request's id, and how `request` ended, from services' store."""
    return json.loads(python(shell, _LEDGER, ident, *([request] if request else [])))


def approve_read(shell, name: str) -> dict:
    return get(shell, f"api/row?id=services/{name}")["approve"]


def made_waiting(shell, base, name: str) -> dict:
    """An unmarked Turn on of `name`, which asks for the operator's approval: the row's
    approval waiting, as the marked read gives it."""
    unmarked(base)
    assert acted(shell, "enable", f"services/{name}")["state"] == "refused"
    unmarked(base, gone=False)
    shown = approve_read(shell, name)
    assert shown["request"] and shown["block"], shown
    return shown


def test_without_the_mark_there_is_no_approve_and_turn_on_asks_so_the_row_waits(approving, desk):
    shell, base = approving
    unmarked(base)
    panel = panel_of(desk)
    part = opened(panel, "nightly")
    expect(part.locator('[data-line="Approval"] [data-line="text"]')).to_have_text("not approved")
    expect(part.locator('[data-part="approve"] [data-line="note"]')).to_have_text(NO_MARK)
    expect(part.locator('[data-part="approve-acts"]')).to_have_count(0)
    expect(part.locator('[data-line="block"]')).to_have_count(0)
    press(part.locator('[data-part="foot"] button').filter(has_text="Turn on"))
    expect(item(panel, "nightly")).to_have_attribute("data-approval", "waiting")
    expect(part.locator('[data-line="heavy"]')).to_have_text("Not done.")
    request = ledger(shell, "services/nightly")["waiting"]
    assert request is not None
    # The server refuses an approve sent anyway, with the page's own words.
    status, said = session(shell).request("POST", "/m/services/api/act", {
        "act": "approve", "id": "services/nightly", "job": "a" * 32, "request": request,
        "digest": "0" * 64})
    assert (status, said.get("refused")) == (422, NO_MARK), (status, said)
    assert ledger(shell, "services/nightly")["waiting"] == request


def test_approve_with_the_mark_approves_the_block_drawn_ends_the_request_and_offers_turn_on(approving, desk):
    shell, base = approving
    shown = made_waiting(shell, base, "weekly")
    panel = panel_of(desk)
    expect(item(panel, "weekly")).to_have_attribute("data-approval", "waiting")
    part = opened(panel, "weekly")
    expect(part.locator('[data-line="Approval"] [data-line="text"]')).to_have_text("waiting for your approval")
    expect(part.locator('[data-line="block"]')).to_have_text("\n".join(shown["block"]))
    expect(part.locator('[data-line="block"]')).to_contain_text("/usr/bin/true weekly-run")
    if shown["code"]:
        expect(part.locator('[data-line="code"]')).to_have_text(f"Code {shown['code']}")
    buttons = part.locator('[data-part="approve-acts"] button')
    expect(buttons).to_have_text(["Approve", "Decline"])
    posts = posts_to(desk, "api/act")
    press(buttons.filter(has_text="Approve"))
    expect(item(panel, "weekly")).to_have_attribute("data-approval", "approved")
    sent = posts[-1].post_data_json
    assert {k: sent[k] for k in ("act", "id", "request", "digest")} == {
        "act": "approve", "id": "services/weekly", "request": shown["request"], "digest": shown["digest"]}, sent
    assert ledger(shell, "services/weekly", shown["request"]) == {"waiting": None, "end": "approved"}
    # Approving turned nothing on: the row is off, and Turn on is offered.
    expect(item(panel, "weekly").locator('[data-line="said"]')).to_have_text(APPROVED_OFF)
    expect(part.locator('[data-part="approve-acts"]')).to_have_count(0)
    expect(part.locator('[data-part="foot"] button').filter(has_text="Turn on")).to_have_count(1)
    row = next(r for r in get(shell, "api/rows")["rows"] if r["id"] == "services/weekly")
    assert row["flag"] is False and row["approval"]["state"] == "approved", row


def test_a_press_whose_digest_moved_is_refused_and_the_row_is_drawn_again_then_decline_ends_it(approving, desk):
    shell, base = approving
    shown = made_waiting(shell, base, "monthly")
    panel = panel_of(desk)
    part = opened(panel, "monthly")
    buttons = part.locator('[data-part="approve-acts"] button')
    expect(buttons).to_have_text(["Approve", "Decline"])

    # The page drew one digest; what reaches the server is another, as when the row
    # changed under the press.
    def moved(route):
        body = {**route.request.post_data_json, "digest": "0" * 64}
        route.continue_(post_data=json.dumps(body))

    desk.route("**/m/services/api/act", moved)
    press(buttons.filter(has_text="Approve"))
    expect(part.locator('[data-line="heavy"]')).to_have_text("Not approved.")
    desk.unroute("**/m/services/api/act")
    expect(item(panel, "monthly")).to_have_attribute("data-approval", "waiting")
    assert ledger(shell, "services/monthly") == {"waiting": shown["request"], "end": None}
    # Drawn again: the block and its acts, with nothing of the refused press offered again.
    expect(part.locator('[data-line="block"]')).to_have_text("\n".join(shown["block"]))
    expect(part.locator('[data-line="ended"] button')).to_have_count(0)
    closed(panel, "monthly")
    part = opened(panel, "monthly")
    posts = posts_to(desk, "api/act")
    press(part.locator('[data-part="approve-acts"] button').filter(has_text="Decline"))
    expect(item(panel, "monthly")).to_have_attribute("data-approval", "declined")
    assert posts[-1].post_data_json["act"] == "decline"
    assert ledger(shell, "services/monthly", shown["request"]) == {"waiting": None, "end": "declined"}
