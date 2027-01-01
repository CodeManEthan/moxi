"""A stored cloud copy's own tab on usage's page in a browser, through a real shell that
starts usage's real page server: under its head the tab says the session's figures are a
lower bound, in usage's word and then sessions' own on what the copy lacks; a local
session's tab says none of it. Its render test looks at the copy's tab at every width:
with `--ui-shots` it shoots it, and without it nothing but the page's strip of tabs,
which scrolls sideways at a phone's width, is cut off.

The shell holds two of `tab_shells`' sessions and one cloud session's copy in sessions'
store, all indexed. No test changes what it holds.
"""

from __future__ import annotations

import sys

import pytest
from playwright.sync_api import expect

from tab_shells import DEAREST, SECOND, SESSIONS, build_index, open_tab, run, seed_shell, view_of

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: The cloud session whose copy the shell's store holds.
CLOUD_KEY = "session_0123456789abcdefABCDEF"

#: Records the cloud session in sessions' list and writes its copy into sessions' store,
#: in the environment it runs in; prints the copy's store id. argv[1] is the session's
#: key, argv[2] the folder its lines name.
COPY_SEED = """
import sys, time
from moxi_sessions import api as sessions
T = sessions.testing
cloud = sessions.cloud
cloud.cloud_add(sys.argv[1], source="hand")
sid = cloud.store_id(sys.argv[1])
cloud.store_dir(make=True)
t = T.ClaudeTranscript(cloud.store_root(), session_id=sid, project=cloud.STORE_PROJECT,
                       cwd=sys.argv[2], start=time.time() - 3600, step=20.0)
for m in range(3):
    t.user("Fix the failing test.")
    t.assistant("Done.", usage=T.usage(input_tokens=200, cache_read=20000 + 5000 * m,
                                       output=1200), request_id=f"req_cloud{m}",
                model="claude-sonnet-4-5")
t.write()
print(sid)
"""

#: sessions' word on what any cloud copy lacks (`cloud.NO_SUBAGENTS`).
NO_SUBAGENTS = ("A cloud copy never holds a subagent's own turns, only the call that "
                "started it and its report.")


#: The copy's store id in each shell, by the shell.
COPY_IDS: dict[int, str] = {}


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    shell = seed_shell(ui_shells, SESSIONS[:2], readings=False, **ui_shell_options)
    work = f"{shell.env['HOME']}/work/proj-a"
    COPY_IDS[id(shell)] = run(shell, sys.executable, "-c", COPY_SEED, CLOUD_KEY, work).strip()
    build_index(shell)
    return shell


def copy_route(shell) -> str:
    return f"sessions/claude/{COPY_IDS[id(shell)]}"


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def tab_of(page, route: str):
    panel = open_tab(page, route)
    tab = view_of(panel).locator("[data-part=session-tab]")
    expect(tab.locator("[data-part=session-name]")).to_be_visible()
    expect(tab.locator("[data-part=session-cost]")).to_be_visible()
    return tab


def test_a_copys_tab_says_its_figures_are_a_lower_bound_and_a_local_ones_does_not(shell, page):
    tab = tab_of(page, copy_route(shell))
    lines = tab.locator("[data-part=lower-bound]")
    expect(lines).to_have_count(2)
    expect(lines.first).to_contain_text("lower bound")
    expect(lines.last).to_have_text(NO_SUBAGENTS)

    for local in (DEAREST, SECOND):
        tab = tab_of(page, f"sessions/claude/{local}")
        expect(tab.locator("[data-part=session-meta]")).to_be_visible()
        expect(tab.locator("[data-part=lower-bound]")).to_have_count(0)


#: The page's strip of tabs, which scrolls sideways at a phone's width whatever tab is
#: open, so the clipped-text check reads its tabs past the shown edge there.
STRIP = "moxi-ui-tabs > div.list"


@pytest.mark.render
def test_a_copys_tab_cuts_off_no_text_at_any_width(shell, page, ui_render, pytestconfig):
    """With `--ui-shots` the copy's tab is shot for the judge; without it, nothing on the
    page but the scrolling strip of tabs is cut off at any width."""
    route = copy_route(shell)
    tab = tab_of(page, route)
    expect(tab.locator("[data-part=lower-bound]")).to_have_count(2)
    if pytestconfig.getoption("--ui-shots"):
        ui_render(page, module="usage", route=route, fixed_text=True)
        return
    read = _browser.read_clipped(page, module="usage", route=route)
    assert {one["width"] for one in read} == set(_browser.CLIP_WIDTHS)
    cut = [f"at {one['width']} px, {one['band']}: {found}" for one in read
           for found in one["found"] if STRIP not in found]
    assert cut == []
