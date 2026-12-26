"""usage's `session-facts` in a browser, through a real shell that starts usage's real page
server, on the small install (core, ui, sessions and usage). Placed alone, as Home places
it, it takes no room, asks usage for its script and `/api/sessions` (with `sort=started`
and `top=500`) and nothing else, and reports to Home each recent session's context figure
by claim, with its 1x mark as `tick` when it has one, then its 1.5x and 2x marks, and no
fact when its context or window is not known or its requests are older than 24 hours. On Home itself the event reaches
`moxi-ui-home`; under the gateway it reads nothing and reports nothing; while the document
is hidden it reads nothing, and reads again once it shows.

The transcripts are written and the index built in the shell's own environment, so they sit
under the shell's home where its page servers read them.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from moxi import modules
from tab_shells import build_index, run

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's session-facts is checked in a browser on Linux; "
                                        "the Windows and macOS runs are owed")]

#: The modules the small install keeps: the core's own, ui, sessions and usage.
SMALL = ("moxi", "ui", "sessions", "usage")

MODEL = "claude-sonnet-4-5"
#: A model with a known context window and input price, and no cache-read price, so a
#: session on it has a context figure and no 1x restart-point mark.
NO_READ_PRICE = "ai21.jamba-1-5-large-v1:0"
#: A model no price table holds, so its context window is unknown.
UNKNOWN_MODEL = "acme-large-1"

WITH_MARK = "0190f000-0000-7000-8000-000000000501"
NO_MARK = "0190f000-0000-7000-8000-000000000502"
NO_WINDOW = "0190f000-0000-7000-8000-000000000503"
OLD = "0190f000-0000-7000-8000-000000000504"

SESSIONS = [
    {"session": WITH_MARK, "project_dir": "atlas-api", "requests": 20, "step": 2000, "ago_s": 1200,
     "model": MODEL},
    {"session": NO_MARK, "project_dir": "kestrel-web", "requests": 6, "step": 2000, "ago_s": 900,
     "model": NO_READ_PRICE},
    {"session": NO_WINDOW, "project_dir": "otter-docs", "requests": 3, "step": 2000, "ago_s": 600,
     "model": UNKNOWN_MODEL},
    {"session": OLD, "project_dir": "harbor-infra", "requests": 6, "step": 2000, "ago_s": 48 * 3600,
     "model": MODEL},
]

#: Writes the Claude transcripts of argv[1] under the shell's harness root.
SEED = """
import json, sys, time
from pathlib import Path
from moxi_sessions import api as sessions
T = sessions.testing
now = time.time()
for spec in json.loads(sys.argv[1]):
    cwd = "/work/" + spec["project_dir"]
    start = now - spec["ago_s"] - 10.0 * spec["requests"]
    t = T.ClaudeTranscript(Path(sessions.root("claude")), session_id=spec["session"],
                           project=cwd.replace("/", "-"), cwd=cwd, start=start, step=10.0)
    for m in range(spec["requests"]):
        write = 10000 if m == 0 else 2000
        t.user("Fix the failing test.")
        t.assistant("Done.", usage=T.usage(input_tokens=200, cache_read=10000 + spec["step"] * m,
                                           cache_write=write, output=1000),
                    request_id=f"req_{spec['session'][-3:]}{m}", model=spec["model"])
    t.write()
"""

# Places usage's component in a hidden host on the shell's document, through the client as
# Home places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async () => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-home-facts", (event) => window.__reports.push(event.detail));
  const element = await client.place(host, "usage", "session-facts", {});
  return element === null ? null : element.localName;
}"""

#: Captures `moxi-home-facts` events fired by `moxi-usage-session-facts` on Home before
#: Home stops their propagation at its hidden host.
_HEAR_HOME_FACTS = """window.__usageFacts = [];
window.addEventListener("moxi-home-facts", (event) => {
  const from = event.composedPath()[0];
  if (from?.localName === "moxi-usage-session-facts") window.__usageFacts.push(event.detail);
}, true);"""

#: A document marked as the gateway's that loads usage's component alone.
_UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/usage/session-facts.js"></script></head><body></body></html>"""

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

#: Attaches the component under the gateway and returns its reports and usage API reads.
_ATTACH_UNDER_GATEWAY = """async () => {
  await customElements.whenDefined("moxi-usage-session-facts");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-facts", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-usage-session-facts"));
  await Promise.all(window.pendingFetches);
  await Promise.resolve();
  const reads = window.fetched.filter((path) => path.startsWith("/m/usage/api/"));
  return { gateway: gateway(), reports, reads };
}"""


def _set_visibility(page, state: str, *, dispatch: bool) -> None:
    """Sets `document.visibilityState` to `state`, firing `visibilitychange` when asked."""
    page.evaluate(
        """({ state, dispatch }) => {
          Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
          if (dispatch) document.dispatchEvent(new Event("visibilitychange"));
        }""",
        {"state": state, "dispatch": dispatch},
    )


def _expected_facts(shell) -> dict:
    """What `session-facts` should report for `shell`'s seeded recent sessions, read from
    the shell's own `/m/usage/api/sessions`."""
    status, data = shell.session().get("/m/usage/api/sessions?sort=started&top=500")
    assert status == 200, data
    by_id = {row["session_id"]: row for row in data["rows"]}
    with_mark = by_id[WITH_MARK]
    no_mark = by_id[NO_MARK]
    marks = {mark["mark"]: mark["tokens"] for mark in with_mark["marks"]}
    one_x = marks["1x"]
    # The 1.5x and 2x marks follow `context`, each only with a number above 0.
    later = [{"label": f"context {name}", "value": marks[name]}
             for name in ("1.5x", "2x") if (marks.get(name) or 0) > 0]
    assert with_mark["context"]["tokens"] > 0 and with_mark["context"]["window"] == 200_000
    assert one_x > 0
    assert no_mark["context"]["tokens"] > 0 and no_mark["context"]["window"] > 0
    assert no_mark["marks"] == []
    assert by_id[NO_WINDOW]["context"]["window"] is None
    return {"facts": [
        {"key": f"claude/{NO_MARK}", "figures": [
            {"label": "context", "value": no_mark["context"]["tokens"],
             "max": no_mark["context"]["window"]}]},
        {"key": f"claude/{WITH_MARK}", "figures": [
            {"label": "context", "value": with_mark["context"]["tokens"],
             "max": with_mark["context"]["window"], "tick": one_x}, *later]},
    ]}


@pytest.fixture(scope="module")
def shell(ui_shells):
    leave_out = [found.name for found in modules.scan() if found.name not in SMALL]
    started = ui_shells(leave_out=leave_out)
    run(started, sys.executable, "-c", SEED, json.dumps(SESSIONS))
    build_index(started)
    return started


def test_it_reports_each_recent_sessions_context_by_claim_and_reads_only_usage(shell, ui_contexts):
    want = _expected_facts(shell)
    page = ui_contexts(shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))

    assert page.evaluate(_PLACE) == "moxi-usage-session-facts"
    assert page.locator("moxi-usage-session-facts").evaluate(
        "(el) => getComputedStyle(el).display") == "none"

    page.wait_for_function(
        "(want) => JSON.stringify(window.__reports.at(-1)) === JSON.stringify(want)", arg=want)
    assert page.evaluate("() => window.__reports.length") == 1

    parts = [urlsplit(url) for url in asked]
    usage_paths = {part.path for part in parts if part.path.startswith("/m/usage/")}
    assert usage_paths == {"/m/usage/session-facts.js", "/m/usage/api/sessions"}, asked
    session_queries = [parse_qs(part.query) for part in parts if part.path == "/m/usage/api/sessions"]
    assert len(session_queries) == 1, session_queries
    assert session_queries[0]["sort"] == ["started"]
    assert session_queries[0]["top"] == ["500"]
    since = datetime.fromisoformat(session_queries[0]["since"][0]).timestamp()
    assert abs((time.time() - 24 * 3600) - since) < 120, session_queries[0]
    others = [part.path for part in parts
              if part.path.startswith("/m/") and not part.path.startswith(("/m/usage/", "/m/ui/"))]
    assert others == [], others


def test_the_event_reaches_home(shell, ui_contexts):
    want = _expected_facts(shell)
    context = ui_contexts(shell)
    context.add_init_script(_HEAR_HOME_FACTS)
    page = context.pages[0]
    page.goto("/m/ui/")

    page.wait_for_function(
        "(want) => JSON.stringify(window.__usageFacts.at(-1)) === JSON.stringify(want)", arg=want)
    keys = page.evaluate("""() => {
      const home = document.querySelector("#moxi-panel > moxi-ui-page")
        ?.shadowRoot?.querySelector("moxi-ui-home");
      const source = home?.sources?.find((item) => item.key === "usage.session-facts");
      return source?.facts?.map((fact) => fact.key) ?? null;
    }""")
    assert keys == [f"claude/{NO_MARK}", f"claude/{WITH_MARK}"]


def test_under_gateway_it_reads_nothing_and_reports_nothing(shell, ui_contexts):
    context = ui_contexts(shell)
    context.add_init_script(_FETCHED)
    page = context.pages[0]
    page.route("**/m/ui/under-gateway", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=_UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(_ATTACH_UNDER_GATEWAY) == {"gateway": True, "reports": [], "reads": []}


def test_it_reads_nothing_while_hidden_and_reads_again_once_shown(shell, ui_contexts):
    want = _expected_facts(shell)
    page = ui_contexts(shell).pages[0]
    reads: list[str] = []
    page.on("request", lambda request: reads.append(request.url)
            if urlsplit(request.url).path == "/m/usage/api/sessions" else None)

    _set_visibility(page, "hidden", dispatch=False)
    assert page.evaluate(_PLACE) == "moxi-usage-session-facts"
    page.evaluate("() => new Promise((done) => setTimeout(done, 100))")
    assert reads == []
    assert page.evaluate("() => window.__reports") == []

    with page.expect_response(lambda answer: "/m/usage/api/sessions" in answer.url and answer.status == 200):
        _set_visibility(page, "visible", dispatch=True)
    page.wait_for_function(
        "(want) => JSON.stringify(window.__reports.at(-1)) === JSON.stringify(want)", arg=want)
    assert len(reads) == 1
    assert page.evaluate("() => window.__reports.length") == 1

    # Hiding again pauses reads and makes no request.
    _set_visibility(page, "hidden", dispatch=True)
    page.evaluate("() => new Promise((done) => setTimeout(done, 100))")
    assert len(reads) == 1
    assert page.evaluate("() => window.__reports.length") == 1

    # Showing again reads once more: a failure reports null, and the next good read puts
    # the facts back.
    page.route("**/m/usage/api/sessions*", lambda route: route.fulfill(status=500, body="no"))
    with page.expect_response(lambda answer: "/m/usage/api/sessions" in answer.url and answer.status == 500):
        _set_visibility(page, "visible", dispatch=True)
    page.wait_for_function("() => window.__reports.length === 2")
    assert page.evaluate("() => window.__reports.at(-1)") is None
    assert len(reads) == 2

    page.unroute("**/m/usage/api/sessions*")
    _set_visibility(page, "hidden", dispatch=True)
    with page.expect_response(lambda answer: "/m/usage/api/sessions" in answer.url and answer.status == 200):
        _set_visibility(page, "visible", dispatch=True)
    page.wait_for_function("() => window.__reports.length === 3")
    assert page.evaluate("() => window.__reports.at(-1)") == want
    assert len(reads) == 3
