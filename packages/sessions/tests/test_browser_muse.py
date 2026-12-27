"""A Grok Build and a Muse Code session opened from seeded roots, in a browser."""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect

from moxi_sessions.testing import GrokSession, MuseSession
from test_browser_list import open_list, row

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="sessions' page is checked in a browser on Linux; "
                                        "the Windows and macOS runs are owed")]


@pytest.fixture(scope="module")
def ui_shell_options(tmp_path_factory) -> dict:
    base = tmp_path_factory.mktemp("grok-muse")
    return {"env": {"CLAUDE_CONFIG_DIR": str(base / "claude-home"),
                    "CODEX_HOME": str(base / "codex-home"),
                    "GROK_HOME": str(base / "grok-home")}}


@pytest.fixture(scope="module")
def seeded(ui_shell) -> dict[str, str]:
    grok = GrokSession(Path(ui_shell.env["GROK_HOME"]) / "sessions")
    grok.user("grok prompt")
    grok.assistant("grok answer", turn_id="p1")
    grok.turn_end("p1")
    grok_path = grok.write(headless=False)
    muse = MuseSession(Path(ui_shell.env["XDG_DATA_HOME"]) / "muse" / "sessions")
    muse.head()
    muse.user("muse prompt")
    muse.started("run-1")
    muse.assistant("muse answer", run_id="run-1")
    muse.terminal(run_id="run-1")
    muse_path = muse.write()
    now = time.time()
    for path in (grok_path, muse_path):
        stamp = int(now * 1_000_000_000)
        os.utime(path, ns=(stamp, stamp))
    return {"grok": grok.session_id, "muse": muse.session_id}


def test_grok_and_muse_sessions_open_from_the_list(seeded, ui_shell, ui_contexts,
                                                   ui_times):
    page = ui_times.context().pages[0]
    view = open_list(page)
    expect(row(view, "grok", seeded["grok"])).to_be_visible()
    expect(row(view, "muse", seeded["muse"])).to_be_visible()
    one, det = None, None
    one = row(view, "muse", seeded["muse"])
    one.get_by_role("button", name=re.compile("^Open ")).click()
    expect(one).to_have_attribute("open", "")
    det = one.locator('[data-part="opened"]')
    expect(det.locator('[data-line="resume"] code')).to_have_text(
        f"muse resume {seeded['muse']}")
    det.get_by_role("link", name="Open", exact=True).click()
    expect(page.locator("#moxi-panel > moxi-sessions-page")).to_contain_text(
        "muse answer")
    ui_times.check(page)
