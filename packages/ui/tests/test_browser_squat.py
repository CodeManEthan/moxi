"""What a squatter leaves in the browser, and what the shell does about it.

A squatter holds the port first: it fills the cookie jar for 127.0.0.1, plants a service
worker with scope `/`, caches a page for a year and writes the origin's storage. Then it
lets the port go and the shell takes it. A planted worker takes the first navigation
still, its update check gets the shell's worker answer, and the second navigation is the
shell's. The sign-in completes with the full jar and clears the cached page and the
storage.

Each test runs in the browser this run uses (`--ui-browser`), and is listed once per
engine, so the engines this run doesn't use show as skipped. The longest script URL is the
longest each engine registers: Chromium 2 MiB, Firefox 1 MiB, less the origin, and a
4,000,000-byte path in WebKit on Linux. WebKit on macOS refuses no long script URL, but
while the machine is idle it never sends the script request for a path past about 1.5 MB
(about 1.2 MB with a full jar), so its registration never settles; under load it now and
then plants such a worker after all. Below that, a long plant there now and then
never settles, or its update check never comes, while another WebKit runs beside it: one
in ten at 1,000,000 bytes alone, and about half at 750,000 beside the gateway's rows. So
there the longest is a 100,000-byte path, which plants every time.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from playwright.sync_api import expect

from moxi_ui.testing import WAIT_MS
from squatter import Squatter

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread")]

ENGINES = ("chromium", "firefox", "webkit")
#: The `a`s in `/m/ui/<a's>/sw.js` for the longest script URL each engine registers.
LONGEST = {"chromium": 2_097_100, "firefox": 1_048_000,
           "webkit": 100_000 if sys.platform == "darwin" else 4_000_000}
#: 180 cookies of 4 KiB: the most Chromium and Firefox keep for one host.
JAR = "/cookies?k=180&s=4096"
#: A worker planted from a long URL takes a while to register.
PLANT_MS = 30_000

WORKERS = "async () => (await navigator.serviceWorker.getRegistrations()).length"
#: Waits in the page until no worker is registered, polling every 0.1 s; false after
#: the given milliseconds.
NO_WORKERS = """async (ms) => {
  const until = Date.now() + ms;
  while ((await navigator.serviceWorker.getRegistrations()).length) {
    if (Date.now() > until) return false;
    await new Promise((done) => setTimeout(done, 100));
  }
  return true;
}"""
KINDS = ("deep", "percent", "long")
#: Waits in the page while its title is `planting`, polling every 0.1 s, for at most the
#: given milliseconds; the title then.
SETTLED = """async (ms) => {
  const until = Date.now() + ms;
  while (document.title === "planting" && Date.now() <= until) {
    await new Promise((done) => setTimeout(done, 100));
  }
  return document.title;
}"""


def _this_run(engine: str, ui_browser) -> None:
    running = ui_browser.browser_type.name
    if engine != running:
        pytest.skip(f"this run uses {running}; run with --ui-browser {engine} for {engine}")


def _plant(contexts, squat, plants: dict[str, int]) -> dict[str, object]:
    """Fill a jar and plant a worker of each kind, each in a context of its own, all in
    one pass: every plant is begun before any is waited for."""
    pages = {}
    for kind in plants:
        page = contexts(SimpleNamespace(url=squat.url), sign_in=False).new_page()
        page.goto(JAR)
        expect(page).to_have_title("filled")
        pages[kind] = page
    for kind, n in plants.items():
        pages[kind].goto(f"/plant?kind={kind}&n={n}")
    for page in pages.values():
        expect(page).to_have_title("planted", timeout=PLANT_MS)
    return pages


@pytest.mark.parametrize("engine", ENGINES)
def test_a_planted_worker_takes_one_navigation_and_is_gone_by_the_second(
        engine, ui_browser, ui_contexts, ui_shells, fixture_site):
    _this_run(engine, ui_browser)
    squat = Squatter().start()
    try:
        planted = _plant(ui_contexts, squat, {kind: LONGEST[engine] for kind in KINDS})
    finally:
        squat.stop()
    shell = ui_shells(site=[fixture_site], port=squat.port)
    for kind, page in planted.items():
        assert page.evaluate(WORKERS) == 1, kind
        page.goto("/m/ui/")
        expect(page, f"the {kind} worker's navigation").to_have_title("squatter")
    # The three update checks run side by side; each page waits for its own. The engine
    # sends one a moment after the navigation the worker took, not during it, so the test
    # waits in the page for the registration to go.
    for kind, page in planted.items():
        assert page.evaluate(NO_WORKERS, WAIT_MS), f"the {kind} worker did not unregister"
    for kind, page in planted.items():
        page.goto("/m/ui/")
        expect(page, f"after the {kind} worker").to_have_title("Moxi: signed out")
        assert page.evaluate(WORKERS) == 0, kind
        shell.sign_in(page)
        expect(page.locator("#moxi-panel > moxi-ui-page")).to_be_attached()


@pytest.mark.parametrize("engine", ENGINES)
def test_a_full_jar_still_signs_in_and_the_sign_in_clears_the_cached_page_and_storage(
        engine, ui_browser, ui_contexts, ui_shells, fixture_site):
    _this_run(engine, ui_browser)
    squat = Squatter().start()
    try:
        context = ui_contexts(SimpleNamespace(url=squat.url), sign_in=False)
        page = context.new_page()
        for path, title in ((JAR, "filled"), ("/storage", "stored"), ("/cached", "squatter cached")):
            page.goto(path)
            expect(page).to_have_title(title)
    finally:
        squat.stop()
    shell = ui_shells(site=[fixture_site], port=squat.port)
    jar = [c for c in context.cookies() if c["name"].startswith("q")]
    assert len(jar) >= 150, len(jar)
    # Before a sign-in the cached page is served without asking the shell.
    page.goto("/cached")
    cached = page.title() == "squatter cached"
    assert cached or engine == "webkit", "the squatter's page was not kept in the cache"
    shell.sign_in(page)
    assert page.evaluate("Object.keys(localStorage)") == ["moxi-ui-key"]
    page.goto("/cached")
    expect(page.locator("#moxi-shell")).to_be_attached()
    expect(page).not_to_have_title("squatter cached")
    # The full jar rides on every request, and the routes still answer.
    page.goto("/m/ui/modules")
    expect(page.locator("#moxi-panel > moxi-ui-page .card[data-module=fixture]")).to_be_visible()
    if not cached:
        pytest.skip("the sign-in completed with the full jar and cleared the storage, but this "
                    "WebKit fetched the year-cached page again before the sign-in, so the "
                    "cache part shows nothing here")


@pytest.mark.parametrize("engine", ENGINES)
def test_a_worker_webkit_registered_from_a_5_000_000_byte_path_stays(
        engine, ui_browser, ui_contexts, ui_shells, fixture_site):
    """The residue the design states for WebKit: its update check is over the shell's head
    limit, so the shell never reaches that worker. A WebKit that changes shows here.

    WebKit on macOS mostly never plants that worker: it sends no script request for a path
    this long, so the plant never settles and the shell's page is the first answer at the
    port. Under load it sometimes plants it, and then the shell never reaches it, as
    elsewhere. Either is the shell's part held. A hung plant holds up later long plants in
    its browser, so there the row runs in a browser of its own."""
    if engine != "webkit":
        pytest.skip(f"{engine} caps the script URL far under the head limit; only WebKit "
                    "registers one this long")
    _this_run(engine, ui_browser)
    if sys.platform == "darwin":
        _on_macos(ui_browser, ui_shells, fixture_site)
        return
    squat = Squatter().start()
    try:
        page = _plant(ui_contexts, squat, {"long": 5_000_000})["long"]
    finally:
        squat.stop()
    ui_shells(site=[fixture_site], port=squat.port)
    _never_reached(page)


def _never_reached(page) -> None:
    """The planted worker answers each navigation and stays: the shell never reaches it."""
    for _ in range(3):
        page.goto("/m/ui/")
        expect(page).to_have_title("squatter")
    assert page.evaluate(WORKERS) == 1


def _on_macos(ui_browser, ui_shells, fixture_site) -> None:
    """The plant settles or not within `PLANT_MS`; with a worker planted the shell never
    reaches it, and with none the shell's page is the first answer at the port."""
    browser = ui_browser.browser_type.launch()
    try:
        squat = Squatter().start()
        try:
            page = browser.new_context(base_url=squat.url).new_page()
            page.goto(JAR)
            expect(page).to_have_title("filled")
            page.goto("/plant?kind=long&n=5000000")
            planted = page.evaluate(SETTLED, PLANT_MS) == "planted"
        finally:
            squat.stop()
        ui_shells(site=[fixture_site], port=squat.port)
        if planted:
            _never_reached(page)
        else:
            page.goto("/m/ui/")
            expect(page).to_have_title("Moxi: signed out")
    finally:
        browser.close()
