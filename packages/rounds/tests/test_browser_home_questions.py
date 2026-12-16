"""rounds' Questions row on Home in a browser, through a real shell that starts rounds' real
page server over `page_kit`'s rounds, of two projects. The shell has only ui, rounds and
projects. The row says how many questions wait on the operator and in which rounds, and
reports them to Home with `needs` 20, the figure `open questions` and one item for every
question, its rounds named as `<project>/<slug>` since the open rounds are of two projects;
a click opens the Rounds page; a question asked while Home is open shows without a reload;
a route that answers 404 reports null, so the row leaves Home; and the clipped-text check
passes over Home at 1280, 1440, 1920 and 390 px with the band hidden, shown, and hidden and
shown again; with `--ui-shots` that test shoots Home instead. On a phone, through a
gateway-mode shell with every module, Home shows no Questions row and the page reads
nothing of rounds'; and under `gateway()` the component itself reads nothing and reports
nothing."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import expect

import page_kit
from moxi import modules
from moxi_rounds import asking
from page_kit import BUSY

pytest.importorskip("moxi_ui.testing", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(180, method="thread")]

#: The modules the shell keeps: a small install.
SMALL = ("ui", "rounds", "projects")
QUESTIONS, HEALTH = "rounds.questions", "ui.health"

#: Keeps the last report each row component sent Home, by its element's name, in
#: `window.homeRows`. Home stops the event at the row's host, so it is heard on its way
#: down, at the window.
ROWS = """window.homeRows = {};
window.addEventListener("moxi-home-row", (event) => {
  window.homeRows[event.composedPath()[0].localName] = event.detail;
}, true);"""

#: Keeps every path the page fetches, in `window.fetched`, before a worker sees it.
FETCHED = """window.fetched = [];
const fetchAs = window.fetch;
window.fetch = function (input, init) {
  window.fetched.push(new URL(input instanceof Request ? input.url : String(input), location.href).pathname);
  return fetchAs.call(this, input, init);
};"""


@pytest.fixture(scope="module")
def ui_shell_options():
    return {"leave_out": [found.name for found in modules.scan() if found.name not in SMALL]}


@pytest.fixture(scope="module")
def shell(ui_shell):
    with page_kit.under(ui_shell):
        page_kit.seed(page_kit.shell_home(ui_shell) / "notes")
    return ui_shell


@pytest.fixture
def home(shell, ui_contexts):
    """A signed-in page on Home that keeps what each row reports."""
    context = ui_contexts(shell)
    context.add_init_script(ROWS)
    page = context.pages[0]
    page.goto("/m/ui/")
    return page


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _line(page):
    return _home(page).locator(f".entry[data-row='{QUESTIONS}'] .row")


def _open(shell) -> list[dict]:
    """The open questions as rounds' route gives them, in its order."""
    status, data = shell.session().get("/m/rounds/api/rounds")
    assert status == 200, data
    return data["waiting"]["questions"]


def _report(page) -> dict:
    return page.evaluate("window.homeRows['moxi-rounds-questions']")


def test_open_questions_need_the_user_with_their_count_one_item_and_their_rounds(shell, home):
    open_ = _open(shell)
    assert len(open_) >= 3
    n = len(open_)
    holders = list(dict.fromkeys(one["holder"] for one in open_))
    line = _line(home)
    expect(line.locator(".label")).to_have_text("Questions")
    expect(line.locator(".fact .heavy")).to_have_text(f"{n} questions")
    expect(line.locator(".fact")).to_contain_text(f"{n} questions wait on you · {holders[0]}")
    # It waits for the user, so it sits above Health.
    rows = _home(home).locator(".entry:not([hidden])").evaluate_all(
        "entries => entries.map((entry) => entry.dataset.row)")
    assert rows.index(QUESTIONS) < rows.index(HEALTH), rows
    report = _report(home)
    assert report["needs"] == 20
    assert report["figures"] == [{"label": "open questions", "value": n}]
    [item] = report["items"]
    assert (item["key"], item["title"], item["words"]) == (
        "questions", f"{n} questions", f"{n} questions wait on you")
    # Two projects' rounds are open, so each round is named with its project; the first two
    # questions are spelled out, the rest counted.
    first, second = open_[0], open_[1]
    assert item["detail"].startswith(f"{first['holder']}: "), item["detail"]
    assert f" · {second['holder']}: " in item["detail"], item["detail"]
    assert item["detail"].endswith(f" · and {n - 2} more"), item["detail"]
    assert BUSY in item["detail"]
    # A question's words are an excerpt, never the whole of a long one.
    assert len(item["detail"]) < 400, item["detail"]


def test_a_click_on_the_questions_row_opens_the_rounds_page(shell, home):
    _line(home).click()
    expect(home).to_have_url(f"{shell.url}/m/rounds/")
    expect(home.locator("#moxi-panel > moxi-rounds-page")).to_be_attached()


def test_a_question_asked_while_home_is_open_shows_without_a_reload(shell, home):
    before = len(_open(shell))
    expect(_line(home).locator(".fact .heavy")).to_have_text(f"{before} questions")
    with page_kit.under(shell):
        asking.ask(BUSY, "Does the export keep its footer?", by="scout", origin=page_kit.PTR)
    expect(_line(home).locator(".fact .heavy")).to_have_text(f"{before + 1} questions")
    assert _report(home)["figures"] == [{"label": "open questions", "value": before + 1}]


def test_a_route_that_answers_404_reports_null_and_the_row_leaves_home(home):
    expect(_line(home).locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ questions$"))
    # rounds went away while Home was open: its route answers 404 from now on.
    home.route("**/m/rounds/api/rounds", lambda route: route.fulfill(
        status=404, content_type="application/json", body='{"error": "not found"}'))
    home.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    expect(_home(home).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()
    assert home.evaluate("'moxi-rounds-questions' in window.homeRows")
    assert _report(home) is None


@pytest.mark.render
def test_home_with_the_questions_row_cuts_off_no_text_at_any_width(home, ui_render):
    expect(_line(home).locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ questions$"))
    ui_render(home, module="ui")


# --- on a phone ----------------------------------------------------------------------------

def phone_kit():
    """ui's phone test kit, reached by name, so the phone test skips where it is missing."""
    return pytest.importorskip("moxi_ui.testing.phone")


@pytest.fixture(scope="module")
def gw(tmp_path_factory):
    """A gateway-mode shell holding its TCP endpoint, and the bridge a phone reaches it
    through."""
    kit = phone_kit()
    shell = kit.gateway_shell(tmp_path_factory.mktemp("gw"))
    bridge = None
    try:
        bridge = kit.PhoneBridge(shell.home, shell.gateway_port).start()
        yield shell, bridge
    finally:
        if bridge is not None:
            bridge.stop()
        shell.stop()


def _reads_of_rounds(page) -> list[str]:
    """The paths of rounds' routes the page read: Home's try at the component's file on the
    phone is not one."""
    return [path for path in page.evaluate("window.fetched") if path.startswith("/m/rounds/api/")]


def test_on_the_phone_home_shows_no_questions_row_and_reads_nothing_of_rounds(gw, ui_browser):
    kit = phone_kit()
    shell, bridge = gw
    browser = bridge.launch(ui_browser.browser_type)
    try:
        context = browser.new_context(**kit.PhoneBridge.context_args(ui_browser.browser_type.name))
        context.set_default_timeout(pytest.importorskip("moxi_ui.testing").WAIT_MS)
        context.add_init_script(ROWS)
        context.add_init_script(FETCHED)
        page = kit.pair_page(context, shell)
        expect(_home(page).locator(f".entry[data-row='{HEALTH}']")).to_be_visible()
        expect(_home(page).locator(f".entry[data-row='{QUESTIONS}']")).to_be_hidden()
        # The page's reads go through the wrapper: Health's own read is among them.
        assert "/m/ui/api/checks" in page.evaluate("window.fetched")
        assert _reads_of_rounds(page) == []
        assert not page.evaluate("'moxi-rounds-questions' in window.homeRows")
    finally:
        browser.close()
        # Every connection through the bridge ends inside the test that opened it.
        bridge.cut()


#: A bare document marked as the gateway's, on the desk's origin, that loads the component
#: alone: the gateway serves no file of rounds', so the phone never loads it itself.
UNDER_GATEWAY = """<!doctype html>
<html lang="en" data-gateway="on" data-gateway-acts="off"><head><meta charset="utf-8">
<script type="module" src="/m/rounds/questions.js"></script></head><body></body></html>"""

#: Attaches the component and gives what it reported once every read it began has had its
#: turn: the reports, the paths of rounds' routes it read, and whether `gateway()` held.
ATTACH = """async () => {
  await customElements.whenDefined("moxi-rounds-questions");
  const { gateway } = await import("/m/ui/client.js");
  const reports = [];
  document.addEventListener("moxi-home-row", (event) => reports.push(event.detail));
  document.body.append(document.createElement("moxi-rounds-questions"));
  await new Promise((done) => setTimeout(done, 0));
  const reads = window.fetched.filter((path) => path.startsWith("/m/rounds/api/"));
  return { gateway: gateway(), reports, reads };
}"""


def test_under_gateway_the_component_reads_nothing_and_reports_nothing(shell, ui_contexts):
    context = ui_contexts(shell)
    context.add_init_script(FETCHED)
    page = context.pages[0]
    page.route(re.compile(r".*/m/ui/under-gateway$"), lambda route: route.fulfill(
        status=200, content_type="text/html; charset=utf-8", body=UNDER_GATEWAY))
    page.goto("/m/ui/under-gateway")
    assert page.evaluate(ATTACH) == {"gateway": True, "reports": [], "reads": []}
