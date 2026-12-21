"""sessions' `session-facts` in a browser, through a real shell that starts sessions' real
page server. Placed alone, as Home places it, it takes no room, asks sessions for its
script and `/api/names` and nothing else, and reports to Home the name typed in Claude
Code for each named session, keyed by the session's claim; a session with no name gives
no fact.

The records are written by `moxi_sessions.testing`'s builders under the roots the shell's
environment names (see `browser_seed`).
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from browser_seed import shell_options
from moxi_sessions.testing import ClaudeTranscript

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' facts are checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

# Places sessions' component in a hidden host on the shell's document, through the client
# as Home places it, and keeps every report it sends in `window.__reports`.
_PLACE = """async () => {
  const client = await import("/m/ui/client.js");
  window.__reports = [];
  const host = document.createElement("div");
  host.hidden = true;
  document.body.append(host);
  host.addEventListener("moxi-home-facts", (event) => window.__reports.push(event.detail));
  const element = await client.place(host, "sessions", "session-facts", {});
  return element === null ? null : element.localName;
}"""

#: A document marked as the gateway's that loads sessions' component alone.
_UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/sessions/session-facts.js"></script></head><body></body></html>"""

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

#: Attaches the component under the gateway and returns its reports and sessions API reads.
_ATTACH_UNDER_GATEWAY = """async () => {
  await customElements.whenDefined("moxi-sessions-session-facts");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-facts", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-sessions-session-facts"));
  await Promise.all(window.pendingFetches);
  await Promise.resolve();
  const reads = window.fetched.filter((path) => path.startsWith("/m/sessions/api/"));
  return { gateway: gateway(), reports, reads };
}"""


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    return shell_options(tmp_path_factory.mktemp("harnesses"))


def _session(env, n: int, name: str | None, at: float) -> str:
    """A Claude Code session last changed at `at`, named `name` when given; its claim."""
    session_id = f"0190b000-0000-7000-8000-{n:012x}"
    t = ClaudeTranscript(Path(env["CLAUDE_CONFIG_DIR"]) / "projects", session_id=session_id,
                         cwd="/work/proj-a", project="-work-proj-a")
    t.user("Do the thing.", origin="human")
    if name is not None:
        t.title(name)
    t.assistant("Done.")
    stamp = int(at * 1_000_000_000)
    os.utime(t.write(), ns=(stamp, stamp))
    return f"claude/{session_id}"


def test_it_reports_each_typed_name_by_claim_and_reads_only_sessions(ui_shell, ui_contexts):
    now = time.time()
    older = _session(ui_shell.env, 1, "release notes", now - 600)
    _session(ui_shell.env, 2, None, now - 300)
    newest = _session(ui_shell.env, 3, "planner", now - 60)
    page = ui_contexts(ui_shell).pages[0]
    asked: list[str] = []
    page.on("request", lambda request: asked.append(urlsplit(request.url).path))

    assert page.evaluate(_PLACE) == "moxi-sessions-session-facts"
    assert page.locator("moxi-sessions-session-facts").evaluate(
        "(el) => getComputedStyle(el).display") == "none"
    want = {"facts": [{"key": newest, "name": "planner"}, {"key": older, "name": "release notes"}]}
    page.wait_for_function(
        "(want) => JSON.stringify(window.__reports.at(-1)) === JSON.stringify(want)", arg=want)

    assert page.evaluate("() => window.__reports.length") == 1
    sessions_asked = {path for path in asked if path.startswith("/m/sessions/")}
    assert sessions_asked == {"/m/sessions/session-facts.js", "/m/sessions/api/names"}, asked
    others = [path for path in asked
              if path.startswith("/m/") and not path.startswith(("/m/sessions/", "/m/ui/"))]
    assert others == [], others


def test_under_gateway_it_reads_nothing_and_reports_nothing(ui_shell, ui_contexts):
    context = ui_contexts(ui_shell)
    context.add_init_script(_FETCHED)
    page = context.pages[0]
    page.route("**/m/ui/under-gateway", lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=_UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(_ATTACH_UNDER_GATEWAY) == {"gateway": True, "reports": [], "reads": []}
