"""turns' `session-facts` in a browser, through a real shell that starts turns' real page
server, on the small install (core, ui and turns). Placed alone, as Home places it, it takes
no room, asks turns for its script, `/api/sessions`, `/api/interactions` and their topics
and nothing else, and reports to Home a fact per session turns can read, keyed by the session's claim:
`working` while a turn is open and `idle` after it ends, with `since` the turn's start while
it works and its end once idle.

The shell, the stand-in endpoints and the helpers are `panel_kit`'s.
"""

from __future__ import annotations

import time
from urllib.parse import urlsplit

import pytest

from panel_kit import MARKS, harness, key_of, on, small

pytestmark = MARKS

__all__ = ["small"]

SID = "aaaaaaaa-1111-4111-8111-111111111111"
SID2 = "bbbbbbbb-2222-4222-8222-222222222222"

# Places turns' component in a hidden host on the shell's document, through the client as
# Home places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async () => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-home-facts", (event) => window.__reports.push(event.detail));
  const element = await client.place(host, "turns", "session-facts", {});
  return element === null ? null : element.localName;
}"""

#: A document marked as the gateway's that loads turns' component alone.
_UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/turns/session-facts.js"></script></head><body></body></html>"""

#: Keeps every path fetched before the component is attached.
_FETCHED = """window.fetched = [];
window.pendingFetches = [];
const fetchAs = window.fetch;
window.fetch = function (input, init) {
  window.fetched.push(new URL(input instanceof Request ? input.url : String(input), location.href).pathname);
  const pending = fetchAs.call(this, input, init);
  window.pendingFetches.push(pending);
  return pending;
};"""

#: Attaches the component under the gateway and returns its reports and turns API reads.
_ATTACH_UNDER_GATEWAY = """async () => {
  await customElements.whenDefined("moxi-turns-session-facts");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-facts", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-turns-session-facts"));
  await Promise.all(window.pendingFetches);
  await Promise.resolve();
  const reads = window.fetched.filter((path) => path.startsWith("/m/turns/api/"));
  return { gateway: gateway(), reports, reads };
}"""


#: The last report's fact for `want`'s key with `want`'s mark and words and a `since`: that
#: time in epoch seconds, else null while there is none yet.
_SINCE_OF = """(want) => { const f = (window.__reports.at(-1)?.facts ?? []).find((one) => one.key === want.key);
  if (f === undefined || f.mark !== want.mark || f.words !== want.words || typeof f.since !== "string") return null;
  return Date.parse(f.since) / 1000; }"""


@pytest.fixture
def small_panel(small, turns_env, monkeypatch):
    return on(small, monkeypatch)


def _claims(listed: dict) -> dict[str, str]:
    """Each listed session's claim, by its row's key."""
    return {row["key"]: f"{row['harness']}/{row['session_id']}" for row in listed["sessions"]}


def test_it_reports_each_session_working_or_idle_by_claim_and_reads_only_turns(
        small_panel, make_endpoint, ui_contexts):
    quiet, _ = make_endpoint(harness("/srv/work/quiet"), session_id=SID)
    moving, fake = make_endpoint(harness("/srv/work/moving"), session_id=SID2)
    claims = _claims(small_panel.listed({key_of(quiet), key_of(moving)}))
    page = ui_contexts(small_panel.shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(urlsplit(request.url).path))

    assert page.evaluate(_PLACE) == "moxi-turns-session-facts"
    assert page.locator("moxi-turns-session-facts").evaluate(
        "(el) => getComputedStyle(el).display") == "none"

    def fact(ep, word: str) -> dict:
        return {"key": claims[key_of(ep)], "mark": word, "words": word}

    both_idle = {"facts": sorted([fact(quiet, "idle"), fact(moving, "idle")], key=lambda f: f["key"])}
    page.wait_for_function(
        """(want) => { const last = window.__reports.at(-1);
          return last !== undefined && last !== null && JSON.stringify(
            [...last.facts].map(({ key, mark, words }) => ({ key, mark, words }))
              .sort((a, b) => a.key < b.key ? -1 : 1)) === JSON.stringify(want.facts); }""",
        arg=both_idle)
    # No turn has ended at either session id yet, so turns names no time.
    assert all("since" not in f for f in page.evaluate("() => window.__reports.at(-1).facts"))

    fake.start_turn()
    working = page.wait_for_function(_SINCE_OF, arg=fact(moving, "working")).json_value()

    fake.end_turn()
    ended = page.wait_for_function(_SINCE_OF, arg=fact(moving, "idle")).json_value()
    # Working, the time is the turn's start; idle again, its end, which comes after it.
    assert time.time() - 120 < working <= ended <= time.time() + 1, (working, ended)
    # A report goes out only when what it says changed.
    reports = page.evaluate("() => window.__reports.map((r) => JSON.stringify(r))")
    assert all(a != b for a, b in zip(reports, reports[1:], strict=False)), reports
    turns_asked = {path for path in asked if path.startswith("/m/turns/")}
    assert turns_asked <= {"/m/turns/session-facts.js", "/m/turns/api/sessions",
                           "/m/turns/api/interactions"}, asked
    assert "/m/turns/api/sessions" in turns_asked
    others = [path for path in asked if path.startswith("/m/") and not path.startswith(("/m/turns/", "/m/ui/"))]
    assert others == [], others


def test_under_gateway_it_reads_nothing_and_reports_nothing(small_panel, ui_contexts):
    context = ui_contexts(small_panel.shell)
    context.add_init_script(_FETCHED)
    page = context.pages[0]
    page.route("**/m/ui/under-gateway", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=_UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(_ATTACH_UNDER_GATEWAY) == {"gateway": True, "reports": [], "reads": []}
