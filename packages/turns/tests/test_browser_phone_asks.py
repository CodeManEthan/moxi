"""Home on the phone while an ACP session holds a request open, through a gateway-mode test
shell reached by `PhoneBridge`: turns' `asks` row is placed there and shows nothing, it
never asks for the sessions or the requests, and no word of the request is on the page."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from moxi.paths import Layout
from moxi_dev.testing import short_dir
from moxi_turns.acp.host import launch
from moxi_turns.acp.profiles import test_profile as make_test_profile

_phone = pytest.importorskip("moxi_ui.testing.phone", reason="ui is not installed")
WAIT_MS = pytest.importorskip("moxi_ui.testing", reason="ui is not installed").WAIT_MS
PhoneBridge, pair_page = _phone.PhoneBridge, _phone.pair_page

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="moxi.ipc's named pipe server comes later")]

FAKE = Path(__file__).with_name("fake_acp_agent.py")
COMMAND = "push made-up-branch"
CALL = {"toolCallId": "call-1", "title": f"Execute `{COMMAND}`", "kind": "execute",
        "rawInput": {"command": COMMAND}}
ASK = {"updates": [], "request": {"toolCall": CALL, "options": [
    {"optionId": "once", "name": "Allow once", "kind": "allow_once"}]}}
WAIT_S = 30.0


@pytest.fixture
def asking(turns_env, tmp_path, monkeypatch):
    """A gateway-mode shell, its bridge, and a host whose agent holds a request open."""
    with short_dir("tpa-") as home:
        shell = _phone.gateway_shell(home)
        bridge = PhoneBridge(shell.home, shell.gateway_port).start()
        monkeypatch.setenv("MOXI_TURNS_RUNTIME_DIR", str(Layout("turns").runtime_dir(shell.env).parent))
        host, endpoint = launch(make_test_profile((sys.executable, str(FAKE))), cwd=tmp_path,
                                env={**os.environ, "FAKE_ACP_ASK": json.dumps(ASK)})
        try:
            endpoint.deliver("ask-given", by="test")
            desk = shell.session()
            deadline = time.monotonic() + WAIT_S
            while True:
                status, data = desk.get("/m/turns/api/interactions")
                if status == 200 and any(row["session_id"] == host.session_id
                                         for row in data["interactions"]):
                    break
                assert time.monotonic() < deadline, (status, data)
                time.sleep(0.1)
            yield shell, bridge
        finally:
            endpoint.stop("the test ended")
            endpoint.wait_closed(10)
            bridge.stop()
            shell.stop()


#: Keeps in the page what turns' asks row reports.
_KEEP_REPORTS = """(() => {
  window.__asks = [];
  window.addEventListener("moxi-home-row", (event) => {
    if (event.composedPath()[0].localName === "moxi-turns-asks") window.__asks.push(event.detail);
  }, true);
})()"""


def test_on_the_phone_the_asks_row_reads_nothing_and_no_word_of_the_request_shows(asking, ui_browser):
    shell, bridge = asking
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(WAIT_MS)
        context.add_init_script(_KEEP_REPORTS)
        asked: list[str] = []
        context.on("request", lambda request: asked.append(request.url))
        page = pair_page(context, shell)
        entry = page.locator(".entry[data-row='turns.asks']")
        expect(entry).to_be_attached()
        expect(entry).to_be_hidden()
        page.wait_for_timeout(1500)
        assert page.evaluate("() => window.__asks") == []
        assert not [url for url in asked if "/m/turns/api/" in url], asked
        assert COMMAND not in page.content()
        assert "asks:" not in page.locator("body").inner_text()
    finally:
        browser.close()
