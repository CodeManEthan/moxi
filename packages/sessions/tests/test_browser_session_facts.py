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
