"""turns' `session-facts` in a browser, through a real shell that starts turns' real page
server, on the small install (core, ui and turns). Placed alone, as Home places it, it takes
no room, asks turns for its script, `/api/sessions` and the topic `sessions` and nothing
else, and reports to Home a fact per session turns can read, keyed by the session's claim:
`working` while a turn is open and `idle` after it ends.

The shell, the stand-in endpoints and the helpers are `panel_kit`'s.
"""

from __future__ import annotations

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
            [...last.facts].sort((a, b) => a.key < b.key ? -1 : 1)) === JSON.stringify(want.facts); }""",
        arg=both_idle)

    fake.start_turn()
    page.wait_for_function(
        "(want) => (window.__reports.at(-1)?.facts ?? []).some((f) => JSON.stringify(f) === JSON.stringify(want))",
        arg=fact(moving, "working"))

    fake.end_turn()
    page.wait_for_function(
        "(want) => (window.__reports.at(-1)?.facts ?? []).some((f) => JSON.stringify(f) === JSON.stringify(want))",
        arg=fact(moving, "idle"))
    # A report goes out only when what it says changed.
    reports = page.evaluate("() => window.__reports.map((r) => JSON.stringify(r))")
    assert all(a != b for a, b in zip(reports, reports[1:], strict=False)), reports
    turns_asked = {path for path in asked if path.startswith("/m/turns/")}
    assert turns_asked <= {"/m/turns/session-facts.js", "/m/turns/api/sessions"}, asked
    assert "/m/turns/api/sessions" in turns_asked
    others = [path for path in asked if path.startswith("/m/") and not path.startswith(("/m/turns/", "/m/ui/"))]
    assert others == [], others
