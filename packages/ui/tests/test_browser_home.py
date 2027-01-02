"""Home in a browser: the main spot and its sentence, the rows Home draws from what row
components report (nothing to report, a late report, needing the user, items and figures Home
does not draw, opening in place, held open, held open bare, a script that does not load), the
column moving aside for a main piece's side panel, the Health row on a kept run and on a real
one, a small install, the colours and the layout at 360 px.

The module's one test shell serves `ui` and the `fixture` module, whose two rows report
only what a test tells them to (tests/fixture/moxi_fixture/web/rows.js). It runs no
doctor and keeps no run, so its Health row reads `Checking…`; the tests of Health start
shells of their own. The tests of the main spot install the fixture with its main piece
(tests/fixture/moxi_fixture/web/main.js)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from moxi import modules
from moxi_dev.testing import wait_for
from moxi_ui.checks import CHECKS_FILE
from moxi_ui.testing import WAIT_S, browser
from moxi_ui.testing.browser import copied, ready_copying, tab
from playwright.sync_api import expect

import fixture_kit
from fixture_kit import CHECK_DETAIL as DETAIL
from fixture_kit import CHECK_FIX as FIX

pytestmark = [pytest.mark.browser, pytest.mark.timeout(90, method="thread")]

# The doctor runs `moxi doctor --json` in a child; a slow machine takes over 30 s for it.
DOCTOR_MS = 60_000

SENTENCE = "Nothing needs you."
# A clock time as Health words it, by the clock on the shell's root (`ui_times`).
CLOCKS = {"12-hour": r"\d{1,2}:\d{2} [AP]M", "24-hour": r"\d{2}:\d{2}"}
ONE, TWO, HEALTH = "fixture.row-one", "fixture.row-two", "ui.health"

FAIL = {"module": "turns", "name": "guard", "state": "fail",
        "detail": "A guard could not check a call, and the call ran unchecked",
        "fix": "moxi config set turns guard.strict false"}
WARN = {"module": "projects", "name": "roots", "state": "warn",
        "detail": "The project proj-a points at a folder that doesn't exist",
        "fix": "moxi projects set proj-a --root DIR"}
PASS = {"module": "ui", "name": "shell", "state": "ok", "detail": "The shell answers",
        "fix": None}

_SAY = """([row, report]) => window.dispatchEvent(
  new CustomEvent("moxi-fixture-row", {detail: {row, report}}))"""

_SIDE = """(detail) => window.dispatchEvent(new CustomEvent("moxi-fixture-side", {detail}))"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _checked(times, at: str) -> str:
    """Health's time for a run kept at `at` (an ISO stamp), as `times`' zone and clock word
    it."""
    when = datetime.fromisoformat(at.replace("Z", "+00:00")).astimezone(ZoneInfo(times.zone))
    if times.clock == "24-hour":
        return f"checked {when.hour:02d}:{when.minute:02d}"
    return f"checked {when.hour % 12 or 12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"


def _kept_at(shell) -> str:
    """When the run `shell` kept was made."""
    return json.loads((shell.state_dir("ui") / CHECKS_FILE).read_text())["at"]


def _expect_checked(page, times, at: str) -> None:
    """Health's row, closed, says when the run at `at` was made, and holds no other time."""
    expect(_line(page, HEALTH).locator(".time")).to_have_text(_checked(times, at))
    times.check(_line(page, HEALTH))


def _home(page):
    return page.locator("#moxi-panel > moxi-ui-page moxi-ui-home")


def _entry(page, key: str):
    return _home(page).locator(f".entry[data-row='{key}']")


def _line(page, key: str):
    return _entry(page, key).locator(".row")


def _say(page, row: str, report) -> None:
    """Have the fixture's row `row` report `report` to Home."""
    expect(_home(page).locator(f"moxi-fixture-{row}")).to_be_attached()
    page.evaluate(_SAY, [row, report])


def _shown(page) -> list[str]:
    """The rows in sight, top first."""
    return _home(page).locator(".entry").evaluate_all(
        """entries => entries.filter((entry) => entry.getBoundingClientRect().height > 0)
             .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
             .map((entry) => entry.dataset.row)""")


def _expect_shown(page, keys: list[str]) -> None:
    for key in keys:
        expect(_line(page, key)).to_be_visible()
    expect(_home(page).locator(".entry:not([hidden])")).to_have_count(len(keys))
    assert _shown(page) == keys


def _others() -> list[str]:
    """Every installed module but ui. A shell that leaves them out shows Home as ui and
    the fixture make it, whatever else this environment holds: another module's main
    piece would take the spot, and its rows would join the fixture's."""
    return [found.name for found in modules.scan() if found.name != "ui"]


@pytest.fixture(scope="module")
def ui_shell_options(fixture_site):
    return {"site": [fixture_site], "leave_out": _others()}


@pytest.fixture
def ui_contexts(ui_contexts):
    """The kit's `ui_contexts`, each signed-in context's page then opening Home, which
    every test here reads. `ui_page` comes from it too."""
    def open_home(*args, **context_args):
        context = ui_contexts(*args, **context_args)
        if context_args.get("sign_in", True):
            context.pages[0].goto("/m/ui/")
        return context

    return open_home


@pytest.fixture(scope="module")
def kept_shell(ui_shells, fixture_site):
    """A shell over the fixture that kept a run with one failing check, one warning and
    one that passes, and runs no doctor. It leaves the other installed modules out too: a
    main piece of theirs could take the focus as it arrives, after a test gave it to a row."""
    return ui_shells(kept={"at": _now(), "rows": [PASS, WARN, FAIL]}, site=[fixture_site],
                     leave_out=_others())


# --- the spot and the rows ---------------------------------------------------------------

def test_home_is_the_sentence_and_the_health_row_until_a_row_reports(ui_page):
    home = _home(ui_page)
    expect(home.get_by_text(SENTENCE)).to_be_visible()
    _expect_shown(ui_page, [HEALTH])
    expect(_line(ui_page, HEALTH).locator(".label")).to_have_text("Health")
    expect(_line(ui_page, HEALTH).locator(".fact")).to_have_text("Checking…")
    # The fixture's rows are placed and have nothing to report.
    expect(home.locator("moxi-fixture-row-one")).to_be_attached()
    expect(home.locator("moxi-fixture-row-one")).to_be_hidden()
    expect(ui_page.locator("#moxi-pages-button")).to_contain_text("Home")
    expect(ui_page).to_have_title("Home - Moxi")
    expect(ui_page.locator("h1")).to_have_count(0)
    # The sentence sits in a spot 150 px high, and the rows start 40 px under it.
    spot = home.locator(".spot").bounding_box()
    assert spot["height"] == 150 and spot["width"] == 680
    assert home.locator(".rows").bounding_box()["y"] == spot["y"] + 150 + 40


def test_a_row_shows_what_its_component_reports_and_goes_when_it_reports_null(ui_page):
    _say(ui_page, "row-one", {"parts": [{"text": "2 running", "heavy": True},
                                        {"text": " · coder goes cold at 19:22"}],
                              "time": "read 19:08"})
    _expect_shown(ui_page, [ONE, HEALTH])
    line = _line(ui_page, ONE)
    expect(line.locator(".label")).to_have_text("Fixture one")
    expect(line.locator(".fact")).to_have_text("2 running · coder goes cold at 19:22")
    expect(line.locator(".fact .heavy")).to_have_text("2 running")
    expect(line.locator(".fact .heavy")).to_have_css("font-weight", "600")
    expect(line.locator(".time")).to_have_text("read 19:08")
    # Home draws the row: the label's column is 96 px, and the line is one line.
    label, fact = line.locator(".label").bounding_box(), line.locator(".fact").bounding_box()
    assert fact["x"] - label["x"] == 96
    assert line.bounding_box()["height"] == _line(ui_page, HEALTH).bounding_box()["height"]
    _say(ui_page, "row-one", None)
    _expect_shown(ui_page, [HEALTH])
    expect(_home(ui_page).get_by_text(SENTENCE)).to_be_visible()


def test_a_long_fact_is_cut_on_one_line(ui_page):
    _say(ui_page, "row-one", {"parts": [{"text": "a fact that runs on " * 12}], "time": "now"})
    fact = _line(ui_page, ONE).locator(".fact")
    expect(fact).to_have_css("text-overflow", "ellipsis")
    assert fact.evaluate("node => node.scrollWidth > node.clientWidth")
    assert _line(ui_page, ONE).bounding_box()["height"] == _line(ui_page, HEALTH).bounding_box()["height"]


def test_a_row_shows_from_a_first_report_that_comes_long_after_home_opened(ui_page):
    ui_page.clock.install()
    ui_page.reload()
    _expect_shown(ui_page, [HEALTH])
    expect(_home(ui_page).locator("moxi-fixture-row-two")).to_be_attached()
    ui_page.clock.fast_forward(8_000)
    _say(ui_page, "row-two", {"parts": [{"text": "here at last"}]})
    _expect_shown(ui_page, [TWO, HEALTH])


def test_a_row_that_needs_the_user_rises_above_the_rest_and_the_sentence_goes(ui_page):
    quiet = {"parts": [{"text": "nothing much"}]}
    _say(ui_page, "row-one", quiet)
    _say(ui_page, "row-two", quiet)
    _expect_shown(ui_page, [ONE, TWO, HEALTH])
    expect(_home(ui_page).get_by_text(SENTENCE)).to_be_visible()
    _say(ui_page, "row-two", {"parts": [{"text": "waits for you"}], "needs": 20})
    _expect_shown(ui_page, [TWO, ONE, HEALTH])
    # The spot keeps its room and says nothing while a row needs the user.
    expect(_home(ui_page).get_by_text(SENTENCE)).to_have_count(0)
    assert _home(ui_page).locator(".spot").bounding_box()["height"] == 150
    # A lower number is the more pressing, whatever the row's fixed place.
    _say(ui_page, "row-one", {"parts": [{"text": "someone is blocked on you"}], "needs": 10})
    _expect_shown(ui_page, [ONE, TWO, HEALTH])
    _say(ui_page, "row-one", {"parts": [{"text": "will run out"}], "needs": 40})
    _expect_shown(ui_page, [TWO, ONE, HEALTH])
    # No row changes colour for it.
    assert (_line(ui_page, TWO).evaluate("node => getComputedStyle(node).color")
            == _line(ui_page, HEALTH).evaluate("node => getComputedStyle(node).color"))
    _say(ui_page, "row-one", quiet)
    _say(ui_page, "row-two", quiet)
    _expect_shown(ui_page, [ONE, TWO, HEALTH])
    expect(_home(ui_page).get_by_text(SENTENCE)).to_be_visible()


def test_a_needing_row_that_sends_items_and_figures_shows_only_its_parts_and_no_row_gets_needs_drawn(
        ui_page):
    items = [{"key": "20261201-1614-planner", "title": "planner", "words": "goes cold at 05:07 PM",
              "harness": "claude", "harness_label": "Claude Code", "model": "opus",
              "detail": "slot 4", "href": "/m/fixture/"},
             {"key": "questions", "title": "3 questions", "words": "wait for an answer",
              "needs": 10}]
    figures = [{"label": "jobs waiting", "value": 9, "harness": "claude"},
               {"label": "Codex weekly", "value": 92, "unit": "%", "max": 100, "tick": 61,
                "harness": "codex"}]
    _say(ui_page, "row-one", {"parts": [{"text": "1 session", "heavy": True},
                                        {"text": " · goes cold soon"}],
                              "time": "read 19:08", "needs": 20, "items": items,
                              "figures": figures})
    _expect_shown(ui_page, [ONE, HEALTH])
    expect(_home(ui_page).get_by_text(SENTENCE)).to_have_count(0)
    line = _line(ui_page, ONE)
    expect(line.locator(".fact")).to_have_text("1 session · goes cold soon")
    expect(line.locator(".time")).to_have_text("read 19:08")
    # The entry is the line and the seat of the component, and nothing of an item or a
    # figure shows.
    children = _entry(ui_page, ONE).evaluate(
        """entry => [...entry.children].map((child) => [child.localName, child.className,
             [...child.children].map((inner) => inner.localName)])""")
    assert children == [["a", "row", ["span", "span", "span"]],
                        ["div", "seat", ["moxi-fixture-row-one"]]]
    home = _home(ui_page)
    for text in ("planner", "goes cold at 05:07 PM", "slot 4", "3 questions", "wait for an answer",
                 "Claude Code", "opus", "jobs waiting", "Codex weekly", "92"):
        expect(home.get_by_text(text)).to_have_count(0)
    # Home sets `needs-drawn` on no component and on nothing else it draws.
    expect(home.locator("[needs-drawn]")).to_have_count(0)
    assert home.locator("moxi-fixture-row-one").evaluate("el => el.hasAttribute('needs-drawn')") is False


def test_a_row_that_opens_shows_its_component_in_place_until_hide(ui_page):
    _say(ui_page, "row-one", {"parts": [{"text": "three things"}], "time": "read 19:08",
                              "opens": True})
    _expect_shown(ui_page, [ONE, HEALTH])
    home = _home(ui_page)
    row = home.get_by_role("button", name=re.compile("Fixture one"))
    inside = home.locator("moxi-fixture-row-one").get_by_test_id("inside")
    expect(row).to_have_attribute("aria-expanded", "false")
    expect(inside).to_be_hidden()
    below = _line(ui_page, HEALTH).bounding_box()["y"]
    row.click()
    expect(row).to_have_attribute("aria-expanded", "true")
    expect(inside).to_be_visible()
    # Home told the component it is open, and shows Hide where the time was.
    expect(inside).to_have_text("Inside row-one, opened")
    expect(row.locator(".time")).to_have_text("Hide")
    # It sits under its row at the fact's column and pushes the rows below down.
    assert inside.bounding_box()["x"] == row.locator(".fact").bounding_box()["x"]
    assert inside.bounding_box()["y"] >= row.bounding_box()["y"] + row.bounding_box()["height"]
    assert _line(ui_page, HEALTH).bounding_box()["y"] > below
    # The component may report other parts while it is open.
    _say(ui_page, "row-one", {"parts": [{"text": "two things"}], "opens": True})
    expect(row.locator(".fact")).to_have_text("two things")
    expect(inside).to_be_visible()
    row.click()
    expect(inside).to_be_hidden()
    expect(inside).to_have_text("Inside row-one")
    expect(row.locator(".time")).to_have_text("")
    assert _line(ui_page, HEALTH).bounding_box()["y"] == below


def test_a_row_that_does_not_open_leads_to_its_modules_page(ui_page):
    _say(ui_page, "row-two", {"parts": [{"text": "see the page"}]})
    _home(ui_page).get_by_role("link", name=re.compile("Fixture two")).click()
    expect(ui_page.locator("#moxi-panel > moxi-fixture-page")).to_be_attached()
    assert ui_page.url.endswith("/m/fixture/")


def test_a_row_that_reports_open_is_shown_opened_with_no_click_and_no_hide(ui_page):
    held = {"parts": [{"text": "two running"}], "time": "2 running", "opens": True, "open": True}
    _say(ui_page, "row-one", held)
    home = _home(ui_page)
    inside = home.locator("moxi-fixture-row-one").get_by_test_id("inside")
    expect(inside).to_be_visible()
    expect(inside).to_have_text("Inside row-one, opened")
    line = _line(ui_page, ONE)
    expect(line.locator(".time")).to_have_text("2 running")
    expect(home.get_by_role("button", name=re.compile("Fixture one"))).to_have_count(0)
    expect(home.get_by_role("link", name=re.compile("Fixture one"))).to_have_count(0)
    line.click()
    expect(inside).to_be_visible()
    # Once it stops asking, the row is closed and opens on a click like any other.
    _say(ui_page, "row-one", {**held, "open": False})
    expect(inside).to_be_hidden()
    row = home.get_by_role("button", name=re.compile("Fixture one"))
    expect(row).to_have_attribute("aria-expanded", "false")
    row.click()
    expect(inside).to_be_visible()
    expect(row.locator(".time")).to_have_text("Hide")


def test_a_bare_row_held_open_has_no_line_and_its_component_takes_the_full_width(ui_page):
    bare = {"parts": [{"text": "two running"}], "time": "2 running", "opens": True, "open": True,
            "bare": True}
    _say(ui_page, "row-one", bare)
    home = _home(ui_page)
    inside = home.locator("moxi-fixture-row-one").get_by_test_id("inside")
    expect(inside).to_have_text("Inside row-one, opened")
    expect(_line(ui_page, ONE)).to_have_count(0)
    expect(_line(ui_page, HEALTH)).to_be_visible()
    assert _shown(ui_page) == [ONE, HEALTH]
    # The component starts where a line starts, not at the fact's column.
    assert inside.bounding_box()["x"] == _line(ui_page, HEALTH).bounding_box()["x"]
    # Without open, bare means nothing: the row has its line and opens on a click.
    _say(ui_page, "row-one", {**bare, "open": False})
    expect(inside).to_be_hidden()
    expect(_line(ui_page, ONE).locator(".fact")).to_have_text("two running")


def test_a_row_whose_script_does_not_load_shows_nothing_and_stays_on_the_modules_page(ui_page):
    ui_page.route(re.compile(r"/m/fixture/.*row-two\.js"), lambda route: route.abort())
    ui_page.reload()
    home = _home(ui_page)
    _say(ui_page, "row-one", {"parts": [{"text": "still here"}]})
    _expect_shown(ui_page, [ONE, HEALTH])
    expect(home.locator("moxi-fixture-row-two")).to_have_count(0)
    expect(home.get_by_text("could not")).to_have_count(0)
    ui_page.goto("/m/ui/modules/fixture")
    row = ui_page.locator("#moxi-panel moxi-ui-modules [data-module=fixture]")
    expect(row.locator("[data-line=Components]")).to_contain_text("Fixture two")


def test_a_main_piece_takes_the_spot_in_place_of_the_sentence(ui_shells, ui_contexts,
                                                              tmp_path_factory):
    site = fixture_kit.install(tmp_path_factory.mktemp("main-site"), main=True)
    page = ui_contexts(ui_shells(site=[site], leave_out=_others())).pages[0]
    home = _home(page)
    piece = home.locator(".spot moxi-fixture-main").get_by_test_id("main")
    expect(piece).to_have_text("The fixture's main piece")
    expect(home.get_by_text(SENTENCE)).to_have_count(0)
    _expect_shown(page, [HEALTH])
    # A row that needs the user leaves the piece where it is.
    _say(page, "row-one", {"parts": [{"text": "waits"}], "needs": 20})
    _expect_shown(page, [ONE, HEALTH])
    expect(piece).to_be_visible()
    # The Modules page's Components `Show` places blocks only, not the piece and not the rows.
    page.goto("/m/ui/modules/fixture/components")
    blocks = page.locator("#moxi-panel moxi-ui-modules .blocks section[data-block]")
    expect(blocks.and_(page.locator("[data-block='fixture.block']"))).to_be_visible()
    named = blocks.evaluate_all("all => all.map((one) => one.dataset.block)")
    assert not {"fixture.main", "fixture.row-one", "fixture.row-two", "ui.health"} & set(named)


def test_the_sentence_waits_for_a_main_piece_and_shows_when_it_does_not_load(
        ui_shells, ui_contexts, tmp_path_factory):
    site = fixture_kit.install(tmp_path_factory.mktemp("slow-site"), main=True)
    shell = ui_shells(site=[site], leave_out=_others())
    context = ui_contexts(shell, sign_in=False)
    held: list = []
    # The piece's script is kept on its way, and any later try for it fails at once.
    context.route(re.compile(r"/m/fixture/main\.js"),
                  lambda route: route.abort() if held else held.append(route))
    page = shell.sign_in(context.new_page())
    home = _home(page)
    _expect_shown(page, [HEALTH])
    # While the script is on its way the spot says nothing.
    expect(home.locator(".spot")).to_have_text("")
    assert len(held) == 1
    held[0].abort()
    # It did not load: the sentence shows.
    expect(home.locator(".spot")).to_have_text(SENTENCE)


# --- keyboard order ----------------------------------------------------------------------

def test_tab_from_the_spot_reaches_a_risen_row_before_the_rows_under_it(ui_page):
    quiet = {"parts": [{"text": "nothing much"}]}
    _say(ui_page, "row-one", quiet)
    _say(ui_page, "row-two", quiet)
    _expect_shown(ui_page, [ONE, TWO, HEALTH])
    _say(ui_page, "row-two", {"parts": [{"text": "waits for you"}], "needs": 20})
    _expect_shown(ui_page, [TWO, ONE, HEALTH])
    # The spot holds nothing to stop on, so Tab from the last stop above the page, the
    # band's last name, enters the rows.
    ui_page.locator("#moxi-pages a").last.focus()
    tab(ui_page)
    expect(_line(ui_page, TWO)).to_be_focused()
    tab(ui_page)
    expect(_line(ui_page, ONE)).to_be_focused()
    tab(ui_page, back=True)
    expect(_line(ui_page, TWO)).to_be_focused()


def test_a_row_that_rises_keeps_the_focus_inside_its_component_and_the_same_component(
        kept_shell, ui_contexts, ui_times):
    ui_times.apply(kept_shell)
    page = ui_contexts(kept_shell, **ui_times.context_args).pages[0]
    home = _home(page)
    quiet = {"parts": [{"text": "nothing much"}], "opens": True}
    _say(page, "row-one", quiet)
    _say(page, "row-two", quiet)
    # The failing check holds Health on top.
    _expect_shown(page, [HEALTH, ONE, TWO])
    _expect_checked(page, ui_times, _kept_at(kept_shell))
    home.get_by_role("button", name=re.compile("Fixture two")).click()
    component = home.locator("moxi-fixture-row-two")
    before = component.element_handle()
    act = component.get_by_role("button", name="Act on row-two")
    act.focus()
    _say(page, "row-two", {**quiet, "needs": 20})
    _expect_shown(page, [TWO, HEALTH, ONE])
    expect(act).to_be_focused()
    # Moved, not placed again: the same element, still told it is open.
    assert component.evaluate("(node, old) => node === old", before)
    expect(component.get_by_test_id("inside")).to_have_text("Inside row-two, opened")
    # It falls back with the focus too.
    _say(page, "row-two", quiet)
    _expect_shown(page, [HEALTH, ONE, TWO])
    expect(act).to_be_focused()


# --- a main piece's side panel -------------------------------------------------------------

@pytest.fixture(scope="module")
def main_shell(ui_shells, tmp_path_factory):
    """A shell whose Home shows the fixture's main piece."""
    site = fixture_kit.install(tmp_path_factory.mktemp("side-site"), main=True)
    return ui_shells(site=[site], leave_out=_others())


def _side_page(main_shell, ui_contexts, width: int):
    """Home with the fixture's main piece placed, in a window `width` px wide."""
    page = ui_contexts(main_shell).pages[0]
    page.set_viewport_size({"width": width, "height": 800})
    expect(_home(page).locator(".spot moxi-fixture-main").get_by_test_id("main")).to_be_visible()
    return page


def _expect_centre(page, centre: float) -> None:
    """The column is 680 px wide with its centre `centre` px from the window's left."""
    expect(_home(page)).to_have_js_property("offsetWidth", 680)
    # Home sets the margin as it hears the event, before the call that sent it returns.
    assert _home(page).evaluate(
        "home => { const box = home.getBoundingClientRect(); return (box.left + box.right) / 2; }"
    ) == centre


def test_a_side_panel_moves_the_column_to_the_centre_of_what_it_leaves_and_0_puts_it_back(
        main_shell, ui_contexts):
    page = _side_page(main_shell, ui_contexts, 1400)
    _expect_centre(page, 700)
    page.evaluate(_SIDE, {"width": 400})
    _expect_centre(page, (1400 - 400) / 2)
    # The piece's fixed panel is still placed in the window: its right edge is the window's.
    panel = _home(page).locator("moxi-fixture-main").get_by_test_id("side")
    expect(panel).to_be_visible()
    box = panel.bounding_box()
    assert box["width"] == 400 and box["x"] + box["width"] == 1400 and box["height"] == 800
    # The column and the rows under it clear the panel.
    spot = _home(page).locator(".spot").bounding_box()
    assert spot["x"] == 160 and spot["x"] + spot["width"] <= box["x"]
    assert _line(page, HEALTH).bounding_box()["x"] == 160
    # Another width moves it again, and 0 puts it back.
    page.evaluate(_SIDE, {"width": 300})
    _expect_centre(page, (1400 - 300) / 2)
    page.evaluate(_SIDE, {"width": 0})
    _expect_centre(page, 700)
    expect(panel).to_be_hidden()


def test_the_column_goes_back_when_the_piece_with_the_side_panel_leaves(main_shell, ui_contexts):
    page = _side_page(main_shell, ui_contexts, 1400)
    page.evaluate(_SIDE, {"width": 400})
    _expect_centre(page, 500)
    page.evaluate(_SIDE, {"leave": True})
    expect(_home(page).locator("moxi-fixture-main")).to_have_count(0)
    _expect_centre(page, 700)


def test_under_1100_px_of_window_a_side_panel_moves_nothing(main_shell, ui_contexts):
    page = _side_page(main_shell, ui_contexts, 1000)
    _expect_centre(page, 500)
    page.evaluate(_SIDE, {"width": 400})
    panel = _home(page).locator("moxi-fixture-main").get_by_test_id("side")
    expect(panel).to_be_visible()
    _expect_centre(page, 500)
    # The panel lies over the page, at the window's right edge.
    box = panel.bounding_box()
    assert box["x"] + box["width"] == 1000 and box["x"] < _home(page).bounding_box()["x"] + 680
    # From 1100 px the column stands beside the panel that is still shown.
    page.set_viewport_size({"width": 1100, "height": 800})
    _expect_centre(page, (1100 - 400) / 2)
    page.set_viewport_size({"width": 1099, "height": 800})
    _expect_centre(page, 1099 / 2)


def test_with_the_core_and_ui_alone_home_is_the_sentence_and_health(ui_shells, ui_contexts, ui_times):
    shell = ui_shells(kept={"at": "2026-12-01T13:12:30Z", "rows": [PASS]}, leave_out=_others())
    ui_times.apply(shell)
    page = ui_contexts(shell, **ui_times.context_args).pages[0]
    home = _home(page)
    expect(home.get_by_text(SENTENCE)).to_be_visible()
    _expect_shown(page, [HEALTH])
    line = _line(page, HEALTH)
    expect(line.locator(".fact")).to_have_text("All checks pass")
    stamp = "6:42 PM" if ui_times.clock == "12-hour" else "18:42"
    expect(line.locator(".time")).to_have_text(f"checked {stamp}")
    ui_times.check(home)
    # Nothing opens while every check passes: the row leads to the full list.
    expect(home.get_by_role("button")).to_have_count(0)
    expect(page.locator("#moxi-pages a")).to_have_text(["Home", "Modules"])
    home.get_by_role("link", name=re.compile("Health")).click()
    expect(page.locator("#moxi-panel moxi-ui-modules [data-module=ui]")).to_be_visible()
    assert page.url.endswith("/m/ui/modules")


# --- Health ------------------------------------------------------------------------------

def test_health_says_what_fails_and_opens_to_only_the_failing_and_warning_checks(
        kept_shell, ui_contexts, ui_times):
    ui_times.apply(kept_shell)
    page = ui_contexts(kept_shell, **ui_times.context_args).pages[0]
    home = _home(page)
    _say(page, "row-one", {"parts": [{"text": "quiet"}]})
    # A failing check puts Health first, heavy, and the sentence goes.
    _expect_shown(page, [HEALTH, ONE])
    expect(home.get_by_text(SENTENCE)).to_have_count(0)
    row = home.get_by_role("button", name=re.compile("Health"))
    expect(row.locator(".fact")).to_have_text(f"1 check failing, 1 warning · {FAIL['detail']}")
    expect(row.locator(".fact .heavy")).to_have_text("1 check failing")
    expect(row.locator(".time")).to_have_text(re.compile(rf"^checked {CLOCKS[ui_times.clock]}$"))
    ui_times.check(home)
    health = home.locator("moxi-ui-health")
    expect(health).to_be_hidden()
    row.click()
    expect(row.locator(".time")).to_have_text("Hide")
    checks = health.locator(".check")
    expect(checks).to_have_count(2)
    failing, warning = checks.nth(0), checks.nth(1)
    expect(failing.locator(".line").nth(0)).to_have_text(re.compile(
        re.escape(FAIL["detail"]) + r"\s*failing$"))
    expect(failing.locator(".failing")).to_have_css("font-weight", "600")
    expect(failing.locator(".line").nth(1)).to_have_text(re.compile(r"turns · guard"))
    expect(failing.locator("code")).to_have_text(FAIL["fix"])
    expect(failing.get_by_role("button", name=re.compile("Copy"))).to_be_visible()
    expect(warning.locator(".line").nth(0)).to_have_text(re.compile(
        re.escape(WARN["detail"]) + r"\s*warning$"))
    expect(warning.locator("code")).to_have_text(WARN["fix"])
    # The check that passes is only counted in the foot.
    expect(health).not_to_contain_text(PASS["detail"])
    foot = health.locator(".foot")
    expect(foot).to_contain_text("Every other check passes")
    expect(foot).to_contain_text(re.compile(rf"checked {CLOCKS[ui_times.clock]}"))
    ui_times.check(health)
    expect(foot.get_by_role("button", name="Check again")).to_be_visible()
    foot.get_by_role("link", name="All checks on Modules").click()
    expect(page.locator("#moxi-panel moxi-ui-modules [data-module=ui]")).to_be_visible()
    assert page.url.endswith("/m/ui/modules")


def test_copy_puts_a_checks_fix_on_the_clipboard(kept_shell, ui_contexts, ui_times, ui_browser):
    if ui_browser.browser_type.name != "chromium":
        pytest.skip("only Chromium grants a test the clipboard")
    ui_times.apply(kept_shell)
    context = ui_contexts(kept_shell, permissions=["clipboard-read", "clipboard-write"],
                          **ui_times.context_args)
    page = context.pages[0]
    home = _home(page)
    _expect_checked(page, ui_times, _kept_at(kept_shell))
    home.get_by_role("button", name=re.compile("Health")).click()
    copy = home.locator("moxi-ui-health .check").nth(0).get_by_role("button")
    copy.click()
    expect(copy).to_have_text("Copied")
    assert page.evaluate("navigator.clipboard.readText()") == FAIL["fix"]


#: A failing check that says what is wrong in a sentence, with its fix in words and a command.
WORDED = {"module": "turns", "name": "guard", "state": "fail",
          "detail": "guard.py: check_call raised TimeoutError",
          "problem": "A guard couldn't check a call, so the call ran unchecked.",
          "fix_words": "Turn strict guards off:", "fix_command": "moxi config set turns guard.strict false",
          "fix": "Turn strict guards off: moxi config set turns guard.strict false"}


def test_health_leads_with_a_checks_sentence_and_copy_takes_its_command_alone(ui_shells, ui_contexts, fixture_site):
    shell = ui_shells(kept={"at": _now(), "rows": [PASS, WORDED]}, site=[fixture_site], leave_out=_others())
    context = ui_contexts(shell)
    ready_copying(context)
    page = context.pages[0]
    home = _home(page)
    row = home.get_by_role("button", name=re.compile("Health"))
    expect(row.locator(".fact")).to_have_text(f"1 check failing · {WORDED['problem']}")
    row.click()
    check = home.locator("moxi-ui-health .check")
    expect(check).to_have_count(1)
    expect(check.locator(".line").nth(0)).to_have_text(re.compile(re.escape(WORDED["problem"]) + r"\s*failing$"))
    expect(check.locator(".line").nth(1)).to_have_text(f"turns · guard · {WORDED['detail']}")
    expect(check.locator("[data-line=fix-words]")).to_have_text(WORDED["fix_words"])
    expect(check.locator("code")).to_have_text(WORDED["fix_command"])
    copy = check.get_by_role("button", name=re.compile("Copy"))
    copy.click()
    expect(copy).to_have_text("Copied")
    assert copied(page) == WORDED["fix_command"]


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_home_renders_open_health_with_worded_and_legacy_fixes(
        ui_shells, ui_contexts, ui_render, fixture_site, monkeypatch):
    legacy = {**FAIL, "name": "worker guard"}
    shell = ui_shells(kept={"at": _now(), "rows": [PASS, WORDED, legacy]},
                      site=[fixture_site], leave_out=_others())
    page = ui_contexts(shell).pages[0]
    open_page = browser._open_page

    def open_health(page, module, route):
        assert route == "#health"
        open_page(page, module, "")
        home = _home(page)
        row = home.get_by_role("button", name=re.compile("Health"))
        expect(row.locator(".fact")).to_have_text(f"2 checks failing · {WORDED['problem']}")
        row.click()
        health = home.locator("moxi-ui-health")
        worded = health.locator("[data-check='turns.guard']")
        expect(worded.get_by_text(WORDED["problem"], exact=True)).to_be_visible()
        expect(worded.get_by_text(WORDED["fix_words"], exact=True)).to_be_visible()
        expect(worded.locator("code")).to_have_text(WORDED["fix_command"])
        expect(worded.get_by_role("button", name="Copy the fix for guard")).to_be_visible()
        old = health.locator("[data-check='turns.worker guard']")
        expect(old.get_by_text(legacy["detail"], exact=True)).to_be_visible()
        expect(old.locator("code")).to_have_text(legacy["fix"])
        expect(old.get_by_role("button", name="Copy the fix for worker guard")).to_be_visible()

    # Each shot opens a fresh Home. Give this view its own shot name and open Health in each one.
    monkeypatch.setattr(browser, "_open_page", open_health)
    ui_render(page, module="ui", route="#health", fixed_text=True)


@pytest.mark.timeout(210, method="thread")    # two runs of the doctor
def test_a_failing_check_of_a_real_run_shows_on_health_and_check_again_runs_the_doctor(
        ui_shells, ui_contexts, fixture_site):
    shell = ui_shells(site=[fixture_site], checks=True, leave_out=["launcher"])
    fixture_kit.fail_check(shell)
    page = ui_contexts(shell).pages[0]
    home = _home(page)
    row = home.get_by_role("button", name=re.compile("Health"))
    expect(row.locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ checks? failing$"),
                                                     timeout=DOCTOR_MS)
    assert _shown(page)[0] == HEALTH
    expect(home.get_by_text(SENTENCE)).to_have_count(0)
    row.click()
    health = home.locator("moxi-ui-health")
    mine = health.locator(".check[data-check='fixture.check']")
    expect(mine).to_contain_text(DETAIL)
    expect(mine).to_contain_text("fixture · check")
    expect(mine.locator("code")).to_have_text(FIX)
    fixture_kit.fail_check(shell, enabled=False)
    health.get_by_role("button", name="Check again").click()
    # While the doctor runs the foot says so and offers no second run.
    expect(health.get_by_role("status")).to_have_text("Checking…")
    expect(health.get_by_role("button", name="Check again")).to_have_count(0)
    expect(mine).to_have_count(0, timeout=DOCTOR_MS)
    expect(health.get_by_role("status")).to_have_count(0, timeout=DOCTOR_MS)


def test_check_again_keeps_the_focus_through_the_run_and_when_the_health_row_falls(
        kept_shell, ui_contexts, ui_times):
    ui_times.apply(kept_shell)
    page = ui_contexts(kept_shell, **ui_times.context_args).pages[0]
    home = _home(page)
    quiet = {"parts": [{"text": "nothing much"}]}
    blocked = {"parts": [{"text": "someone is blocked on you"}], "needs": 10}
    _say(page, "row-one", quiet)
    _expect_shown(page, [HEALTH, ONE])
    _expect_checked(page, ui_times, _kept_at(kept_shell))
    home.get_by_role("button", name=re.compile("Health")).click()
    health = home.locator("moxi-ui-health")
    # The run is held until the test answers it.
    held: list = []
    page.route("**/m/ui/api/checks/run", lambda route: held.append(route))
    again = health.get_by_role("button", name="Check again")
    again.focus()
    page.keyboard.press("Enter")
    checking = health.get_by_role("status")
    expect(checking).to_be_focused()
    assert len(held) == 1
    # The row falls while the run goes, and the focus stays with it.
    _say(page, "row-one", blocked)
    expect(_line(page, ONE).locator(".fact")).to_have_text("someone is blocked on you")
    _expect_shown(page, [ONE, HEALTH])
    expect(checking).to_be_focused()
    ran = "2026-12-01T13:12:30Z"
    held[0].fulfill(json={"at": ran, "running": False, "rows": [PASS, WARN, FAIL],
                          "error": None})
    expect(again).to_be_focused()
    expect(health.locator(".foot")).to_contain_text(_checked(ui_times, ran))
    ui_times.check(health)
    # And rises and falls again with the focus on Check again.
    _say(page, "row-one", quiet)
    expect(_line(page, ONE).locator(".fact")).to_have_text("nothing much")
    _expect_shown(page, [HEALTH, ONE])
    expect(again).to_be_focused()
    _say(page, "row-one", blocked)
    expect(_line(page, ONE).locator(".fact")).to_have_text("someone is blocked on you")
    _expect_shown(page, [ONE, HEALTH])
    expect(again).to_be_focused()


_SHOW = """(hidden) => {
  Object.defineProperty(document, "visibilityState", {configurable: true,
                        get: () => hidden ? "hidden" : "visible"});
  Object.defineProperty(document, "hidden", {configurable: true, get: () => hidden});
  document.dispatchEvent(new Event("visibilitychange"));
}"""


@pytest.mark.timeout(150, method="thread")    # one run of the doctor
def test_health_asks_again_when_the_document_is_shown_and_an_old_run_starts_a_new_one(
        ui_shells, ui_contexts, ui_times, fixture_site):
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
    shell = ui_shells(kept={"at": old, "rows": [PASS]}, site=[fixture_site], checks=True,
                      leave_out=["launcher"])
    fixture_kit.fail_check(shell)
    ui_times.apply(shell)
    context = ui_contexts(shell, sign_in=False, **ui_times.context_args)
    # The read Health makes when it is placed does not arrive, so the old run stays kept.
    context.route("**/m/ui/api/checks", lambda route: route.abort())
    page = context.new_page()
    shell.sign_in(page)
    row = _line(page, HEALTH)
    expect(row.locator(".fact")).to_have_text("All checks pass")
    _expect_checked(page, ui_times, old)
    context.unroute("**/m/ui/api/checks")
    # Hidden asks nothing; shown again asks, and the old run starts a new one.
    asked: list[str] = []
    page.on("request", lambda r: asked.append(r.url) if r.url.endswith("/api/checks") else None)
    page.evaluate(_SHOW, arg=True)
    with page.expect_response(lambda r: r.url.endswith("/m/ui/api/checks")) as first:
        page.evaluate(_SHOW, arg=False)
    assert len(asked) == 1 and first.value.json()["running"] is True
    expect(row.locator(".fact .heavy")).to_have_text(re.compile(r"^\d+ checks? failing$"),
                                                     timeout=DOCTOR_MS)
    # The run it kept is fresh now: shown again, Health asks and no run starts.
    page.evaluate(_SHOW, arg=True)
    with page.expect_response(lambda r: r.url.endswith("/m/ui/api/checks")) as second:
        page.evaluate(_SHOW, arg=False)
    answer = second.value.json()
    assert answer["running"] is False and answer["at"] > old
    _expect_checked(page, ui_times, answer["at"])
    status, kept = shell.session().get("/m/ui/api/checks")
    assert status == 200 and kept["at"] == answer["at"] and kept["running"] is False


def test_a_run_that_could_not_run_says_why_and_offers_check_again(ui_shells, ui_contexts, ui_times):
    why = "the doctor gave no answer within 60 s"
    at = _now()
    shell = ui_shells(kept={"at": at, "rows": [], "error": why}, leave_out=_others())
    ui_times.apply(shell)
    page = ui_contexts(shell, **ui_times.context_args).pages[0]
    home = _home(page)
    row = home.get_by_role("button", name=re.compile("Health"))
    expect(row.locator(".fact")).to_have_text(f"The checks could not run · {why}")
    _expect_checked(page, ui_times, at)
    expect(home.get_by_text(SENTENCE)).to_have_count(0)
    row.click()
    health = home.locator("moxi-ui-health")
    expect(health.locator(".check")).to_have_text(why)
    expect(health.locator(".foot")).not_to_contain_text("Every other check passes")
    expect(health.get_by_role("button", name="Check again")).to_be_visible()


# --- colours and width -------------------------------------------------------------------

_COLOURS = """() => {
  const home = document.querySelector("#moxi-panel > moxi-ui-page").shadowRoot.querySelector("moxi-ui-home");
  const row = home.shadowRoot.querySelector(".entry:not([hidden]) .row");
  const probe = document.createElement("div");
  const token = (name) => {
    probe.style.color = `var(--moxi-${name})`;
    home.shadowRoot.append(probe);
    const seen = getComputedStyle(probe).color;
    probe.remove();
    return seen;
  };
  return {
    text: getComputedStyle(row).color, textToken: token("text"),
    label: getComputedStyle(row.querySelector(".label")).color, dimToken: token("text-dim"),
    line: getComputedStyle(row).borderBottomColor, lineToken: token("border"),
    page: getComputedStyle(document.body).backgroundColor,
  };
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_home_takes_its_colours_from_the_theme_in_light_and_dark(kept_shell, ui_contexts, ui_times,
                                                                 scheme):
    ui_times.apply(kept_shell)
    page = ui_contexts(kept_shell, color_scheme=scheme, **ui_times.context_args).pages[0]
    expect(_line(page, HEALTH)).to_be_visible()
    _expect_checked(page, ui_times, _kept_at(kept_shell))
    plain = page.evaluate(_COLOURS)
    assert plain["text"] == plain["textToken"]
    assert plain["label"] == plain["dimToken"] != plain["text"]
    assert plain["line"] == plain["lineToken"]
    page.evaluate("document.documentElement.dataset.themeName = 'midnight-neon'")
    neon = page.evaluate(_COLOURS)
    assert neon["text"] == neon["textToken"] and neon["line"] == neon["lineToken"]
    assert (neon["text"], neon["page"]) != (plain["text"], plain["page"])


def test_at_360_px_the_label_and_time_share_a_line_and_the_fact_wraps_under(
        kept_shell, ui_contexts, ui_times, ui_width_check):
    ui_times.apply(kept_shell)
    page = ui_contexts(kept_shell, **ui_times.context_args).pages[0]
    page.set_viewport_size({"width": 360, "height": 800})
    _say(page, "row-one", {"parts": [{"text": "a fact that runs on " * 6}], "time": "read 19:08"})
    home = _home(page)
    _expect_checked(page, ui_times, _kept_at(kept_shell))
    home.get_by_role("button", name=re.compile("Health")).click()
    expect(home.locator("moxi-ui-health .foot")).to_contain_text(_checked(ui_times, _kept_at(kept_shell)))
    # The fixture's row writes its own time ("read 19:08"), so only Health's text is checked.
    ui_times.check(home.locator("moxi-ui-health"))
    ui_width_check(page)
    line = _line(page, ONE)
    label, when, fact = (line.locator(f".{part}").bounding_box() for part in ("label", "time", "fact"))
    assert label["y"] == when["y"] and fact["y"] >= label["y"] + label["height"]
    assert fact["height"] > label["height"] * 2, "the fact wraps"
    # The column is the page less its 16 px margins; an opened row starts 2 px in.
    assert line.bounding_box()["x"] == 16 and line.bounding_box()["width"] == 328
    inside = home.locator("moxi-ui-health .check").first.bounding_box()
    assert inside["x"] == 18


# --- the desk layout ---------------------------------------------------------------------

#: What the desk's fixture adds to the fixture's announcement: a component in three of the
#: desk's sections, the `tools` one turning the desk layout on, and a row the shell
#: refuses for its `about`.
DESK = '''
COMPONENTS["log"] = {"script": "log.js", "title": "Fixture log", "doc": "Launches",
                     "contract": 1, "place": "block", "home": True, "home_as": "log", "order": 999}
COMPONENTS["tools"] = {"script": "tools.js", "title": "Fixture tools", "doc": "A box per tool",
                       "contract": 1, "place": "block", "home": True, "home_as": "tools",
                       "about": ["harness", "session"], "order": 10}
COMPONENTS["agents"] = {"script": "agents.js", "title": "Fixture agents", "doc": "Agents",
                        "contract": 1, "place": "block", "home": True, "home_as": "agents"}
COMPONENTS["broken"] = {"script": "row-one.js", "title": "Fixture broken", "doc": "Refused",
                        "contract": 1, "place": "block", "home": True, "home_as": "row",
                        "about": "project"}
'''


@pytest.fixture(scope="module")
def desk_shell(ui_shells, tmp_path_factory):
    """A shell whose fixture declares the desk's sections, each a stand-in drawn by the
    fixture's rows script (tests/fixture/moxi_fixture/web/rows.js)."""
    site = fixture_kit.install(tmp_path_factory.mktemp("desk-site"), main=True)
    target = site / "moxi_fixture"
    with (target / "module.py").open("a") as fh:
        fh.write(DESK)
    for name in ("agents", "log", "tools"):
        (target / "web" / f"{name}.js").write_text(
            f'import {{ defineRow }} from "./rows.js";\n\ndefineRow("{name}");\n')
    return ui_shells(site=[site], leave_out=_others())


def _desk(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell).pages[0]
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(_home(page).locator("moxi-fixture-tools")).to_be_attached()
    return page


def _count(page):
    return _home(page).locator("moxi-ui-home-count").get_by_test_id("count")


def test_a_tools_component_turns_on_the_desk_with_the_sections_in_order_and_no_row_lines(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    home = _home(page)
    expect(home.locator("moxi-ui-home-count h1")).to_have_text("Home")
    expect(_count(page)).to_have_text(re.compile(r"^\s*Nothing running\s*·\s*couldn't read Fixture broken\s*$"))
    expect(home.locator(".spot moxi-fixture-main").get_by_test_id("main")).to_be_visible()
    assert home.locator("[data-section]").evaluate_all("all => all.map((one) => one.dataset.section)") == [
        "agents", "tools", "log"]
    tops = [home.locator(selector).bounding_box()["y"] for selector in (
        "moxi-ui-home-count", ".spot", "[data-section=agents]", "[data-section=tools]", "[data-section=log]")]
    assert tops == sorted(tops)
    expect(home.locator("[data-section=tools]").get_by_text("Inside tools")).to_be_visible()
    # Rows are placed and report, and draw no line.
    expect(home.locator(".rows")).to_have_count(0)
    expect(home.locator("moxi-fixture-row-one")).to_be_attached()
    expect(home.locator("moxi-fixture-row-one")).to_be_hidden()
    _say(page, "row-one", {"parts": [{"text": "quiet"}]})
    expect(home.get_by_text("quiet")).to_have_count(0)
    assert home.locator("moxi-ui-home-count").bounding_box()["width"] == 1120


def test_the_desks_column_narrows_beside_a_side_panel_and_keeps_clear_of_the_windows_edge(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    side = _home(page).locator("moxi-fixture-main").get_by_test_id("side")

    def column() -> tuple[float, float]:
        box = _home(page).bounding_box()
        return box["x"], box["x"] + box["width"]

    for width in (1024, 1280, 1400, 1520, 1920):
        page.set_viewport_size({"width": width, "height": 900})
        room = min(1120, width - 64)
        centred = ((width - room) / 2, (width + room) / 2)
        assert column() == centred
        page.evaluate(_SIDE, {"width": 400})
        expect(side).to_be_visible()
        beside = min(1120, width - 400 - 64)
        assert column() == ((width - 400 - beside) / 2, (width - 400 + beside) / 2)
        assert column()[0] >= 32 and column()[1] <= side.bounding_box()["x"] - 32
        page.evaluate(_SIDE, {"width": 0})
        assert column() == centred
    # Under 600 px beside the panel the column stays and the panel lies over the page, and
    # it moves again as the window grows with the panel still shown.
    page.set_viewport_size({"width": 999, "height": 900})
    page.evaluate(_SIDE, {"width": 400})
    assert column() == (32, 967)
    page.set_viewport_size({"width": 1000, "height": 900})
    wait_for(lambda: column() == (32, 568), WAIT_S, what=lambda: f"the column beside the panel, not {column()}")


def test_the_number_is_the_list_and_also_stands_at_its_end(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    home = _home(page)
    _say(page, "row-one", {"parts": [{"text": "Mail for 2 names", "heavy": True}], "needs": 20})
    _say(page, "row-two", {"parts": [{"text": "2 questions"}], "needs": 20, "items": [
        {"key": "q1", "title": "Pick a layout", "words": "waits for an answer", "detail": "home-design",
         "href": "/m/fixture/"},
        {"key": "q2", "title": "Pick a colour", "words": "waits for an answer"},
        {"key": "w", "title": "Codex weekly", "words": "runs out about 3:40 PM", "needs": 40,
         "harness": "codex"}]})
    _say(page, "agents", {"parts": [{"text": "2 checks failing", "heavy": True}, {"text": " · detail"}],
                          "needs": 30})
    _say(page, "log", {"parts": [{"text": "runs out"}], "needs": 40})
    _say(page, "tools", {"parts": [], "figures": [
        {"label": "Claude Code", "value": 9, "harness": "claude"},
        {"label": "jobs running", "value": 2}, {"label": "waiting", "value": 110}],
        "also": {"text": "125 jobs also wait on the Fixture page", "href": "/m/fixture/"}})
    expect(_count(page)).to_have_text(re.compile(
        r"^\s*9 running\s*·\s*3 need you\s*·\s*2 jobs running, 110 waiting\s*·\s*2 checks failing"
        r"\s*·\s*couldn't read Fixture broken\s*$"))
    button = home.get_by_role("button", name="3 need you")
    expect(button).to_have_attribute("aria-expanded", "false")
    needs = home.get_by_test_id("needs")
    expect(needs).to_have_count(0)
    button.click()
    expect(button).to_have_attribute("aria-expanded", "true")
    expect(needs.locator("[data-item]")).to_have_count(3)
    assert needs.locator("[data-group]").evaluate_all("all => all.map((one) => one.dataset.group)") == [
        "fixture.row-one", "fixture.row-two"]
    expect(needs.locator("[data-group] .gh")).to_have_text(["Fixture one1", "Fixture two2"])
    expect(needs.locator("[data-item] .title")).to_have_text(["Fixture one", "Pick a layout", "Pick a colour"])
    expect(needs.locator("[data-item=q1] .detail")).to_have_text("home-design")
    expect(needs.get_by_text("Codex weekly")).to_have_count(0)
    # Also is the list's last line, a link, never counted.
    assert needs.evaluate("list => list.lastElementChild.className") == "also"
    expect(needs.locator(".also a")).to_have_text("125 jobs also wait on the Fixture page")
    # The tool box takes the harness's item at 40 as a note, through its facts.
    expect(home.locator("moxi-fixture-tools").get_by_test_id("facts")).to_contain_text('"notes"')
    # One fewer item, one fewer in the number and in the list.
    _say(page, "row-one", None)
    expect(home.get_by_role("button", name="2 need you")).to_be_visible()
    expect(needs.locator("[data-item]")).to_have_count(2)
    home.get_by_role("button", name="2 need you").click()
    expect(needs).to_have_count(0)


def test_the_open_list_is_closed_once_the_count_was_at_none(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    home = _home(page)
    mail = {"parts": [{"text": "Mail for 2 names", "heavy": True}], "needs": 20}
    _say(page, "row-one", mail)
    button = home.get_by_role("button", name="1 needs you")
    button.click()
    expect(home.get_by_test_id("needs")).to_be_visible()
    _say(page, "row-one", None)
    expect(button).to_have_count(0)
    _say(page, "row-one", mail)
    expect(button).to_have_attribute("aria-expanded", "false")
    expect(home.get_by_test_id("needs")).to_have_count(0)


def test_failing_words_open_a_row_under_the_line_and_leave_a_section_where_it_stands(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    home = _home(page)
    _say(page, "row-one", {"parts": [{"text": "3 checks failing", "heavy": True}], "needs": 30, "opens": True})
    _say(page, "agents", {"parts": [{"text": "1 agent down", "heavy": True}], "needs": 30, "opens": True})
    row, words = home.locator("moxi-fixture-row-one"), home.get_by_role("button", name="3 checks failing")
    expect(words).to_have_attribute("aria-expanded", "false")
    expect(row).to_be_hidden()
    words.click()
    expect(words).to_have_attribute("aria-expanded", "true")
    expect(row).to_be_visible()
    count = home.locator("moxi-ui-home-count").bounding_box()
    assert count["y"] < row.bounding_box()["y"] < count["y"] + count["height"]
    words.click()
    expect(words).to_have_attribute("aria-expanded", "false")
    expect(row).to_be_hidden()
    # Open when the failure ends, it is closed when the next one comes.
    words.click()
    expect(row).to_be_visible()
    _say(page, "row-one", {"parts": [{"text": "all good"}], "opens": True})
    expect(words).to_have_count(0)
    _say(page, "row-one", {"parts": [{"text": "3 checks failing", "heavy": True}], "needs": 30, "opens": True})
    expect(words).to_have_attribute("aria-expanded", "false")
    expect(row).to_be_hidden()
    # A section's words are a link to its module's page, or plain words with no page.
    expect(home.get_by_role("button", name="1 agent down")).to_have_count(0)
    expect(_count(page)).to_contain_text("1 agent down")
    expect(home.locator("[data-section=agents]").get_by_text("Inside agents")).to_be_visible()


def test_the_desks_sections_are_shown_from_the_top_down_as_each_reports_or_fails(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell).pages[0]
    # The page's clock stands still, so the limit on the wait never passes by itself.
    page.clock.install()
    page.clock.pause_at(datetime.now().astimezone() + timedelta(seconds=5))
    page.reload()
    home = _home(page)

    def inside(name: str):
        return home.locator(f"[data-section={name}]").get_by_text(f"Inside {name}")

    def drawn() -> bool:
        page.clock.run_for(1)  # the shell's own timers of no delay
        return inside("agents").is_visible() and inside("log").count() == 1

    wait_for(drawn, WAIT_S, what="the desk, drawn")
    expect(inside("tools")).to_be_hidden()
    _say(page, "agents", {"parts": []})
    expect(inside("tools")).to_be_visible()
    expect(inside("log")).to_be_hidden()
    # A report of nothing is an answer too.
    _say(page, "tools", None)
    expect(inside("log")).to_be_visible()


# The fixture serves all three scripts, but the first modules list only announces Tools.
# Each later announcement goes through the client's usual push subscription.
_TOOLS_FIRST = r"""(() => {
  const fetched = window.fetch.bind(window);
  const names = new Set(["tools"]);
  const encoder = new TextEncoder();
  let full, stream;
  const list = () => ({...full, modules: full.modules.map((mod) => mod.name !== "fixture" ? mod : {
    ...mod, components: mod.components.filter((comp) =>
      !["agents", "log", "tools"].includes(comp.name) || names.has(comp.name)),
  })});
  const send = () => stream.enqueue(encoder.encode(`event: ui.modules\ndata: ${JSON.stringify(list())}\n\n`));
  window.fetch = async (input, init) => {
    const url = new URL(input, location.href);
    if (url.pathname === "/m/ui/api/modules") {
      full = await (await fetched(input, init)).json();
      return Response.json(list());
    }
    if (url.pathname === "/m/ui/api/push") {
      const body = new ReadableStream({start(controller) { stream = controller; send(); }});
      return new Response(body, {headers: {"Content-Type": "text/event-stream"}});
    }
    return fetched(input, init);
  };
  window.announceSections = (sections) => {
    for (const name of sections) names.add(name);
    send();
  };
})()"""

DESK_FILL_MS = 1000


@pytest.fixture
def tools_only_desk(desk_shell, ui_contexts):
    page = ui_contexts(desk_shell).pages[0]
    page.add_init_script(_TOOLS_FIRST)
    page.clock.install()
    page.clock.pause_at(datetime.now().astimezone() + timedelta(seconds=5))
    page.reload()

    def drawn() -> bool:
        page.clock.run_for(1)
        return _home(page).get_by_role("button", name="Act on tools").is_visible()

    wait_for(drawn, WAIT_S, what="Tools on the first desk")
    return page


@pytest.mark.parametrize("ready_by", ["report", "limit"])
def test_sections_that_join_during_the_first_fill_wait_in_order(tools_only_desk, ready_by):
    page = tools_only_desk
    home = _home(page)
    expect(home.get_by_text("Inside agents")).to_have_count(0)
    half_ms = DESK_FILL_MS // 2
    page.clock.run_for(half_ms)
    page.evaluate("window.announceSections", ["agents", "log"])
    expect(home.get_by_text("Inside agents")).to_be_visible()
    expect(home.get_by_text("Inside log")).to_be_attached()
    expect(home.get_by_text("Inside tools")).to_be_hidden()
    expect(home.get_by_text("Inside log")).to_be_hidden()
    if ready_by == "report":
        _say(page, "agents", None)
        expect(home.get_by_role("button", name="Act on tools")).to_be_visible()
        expect(home.get_by_text("Inside log")).to_be_hidden()
        _say(page, "tools", None)
    else:
        page.clock.run_for(half_ms)
    expect(home.get_by_text("Inside log")).to_be_visible()


@pytest.mark.parametrize("ready_by", ["report", "limit"])
def test_a_section_that_joins_a_filled_home_takes_no_room_until_ready(tools_only_desk, ready_by):
    page = tools_only_desk
    home = _home(page)
    _say(page, "tools", None)
    tools = home.get_by_role("button", name="Act on tools")
    before = tools.bounding_box()
    page.evaluate("window.announceSections", ["agents"])
    agents = home.get_by_text("Inside agents")
    expect(agents).to_be_attached()
    expect(agents).to_be_hidden()
    expect(tools).to_be_visible()
    assert tools.bounding_box() == before

    if ready_by == "report":
        _say(page, "agents", None)
    else:
        page.clock.run_for(DESK_FILL_MS - 1)
        expect(agents).to_be_hidden()
        assert tools.bounding_box() == before
        page.clock.run_for(1)
    expect(agents).to_be_visible()
    assert tools.bounding_box()["y"] > before["y"]


def test_a_press_counts_when_the_page_moves_the_control_and_only_then(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    for name in ("agents", "tools", "log"):
        _say(page, name, {"parts": []})
    home = _home(page)
    act = home.get_by_role("button", name="Act on log")
    act.evaluate("node => { window.pressed = 0; node.addEventListener('click', () => { window.pressed += 1; }); }")
    tools = home.locator("moxi-fixture-tools")

    def press(*, grow_px: int, slide_px: int) -> None:
        """Press the button, make the section above `grow_px` px taller, move the pointer
        `slide_px` px to the right, and release."""
        act.hover()
        box = act.bounding_box()
        page.mouse.down()
        if grow_px:
            tools.evaluate("(node, px) => { node.style.height = `${node.offsetHeight + px}px`; }", grow_px)
            wait_for(lambda: act.bounding_box()["y"] > box["y"] + box["height"], WAIT_S, what="the button, pushed away")
        if slide_px:
            page.mouse.move(box["x"] + box["width"] / 2 + slide_px, box["y"] + box["height"] / 2)
        page.mouse.up()
        # A press that counts clicks in a task of its own, after the release.
        page.evaluate("() => new Promise((done) => setTimeout(done, 50))")

    press(grow_px=0, slide_px=0)
    assert page.evaluate("window.pressed") == 1
    press(grow_px=60, slide_px=0)
    assert page.evaluate("window.pressed") == 2
    # Pulled off the button by the pointer, whether the page moved or not, it is let go.
    press(grow_px=0, slide_px=300)
    press(grow_px=60, slide_px=300)
    assert page.evaluate("window.pressed") == 2


def test_unread_is_said_until_a_good_report_and_a_silent_component_is_never_named(desk_shell, ui_contexts):
    page = _desk(desk_shell, ui_contexts)
    _say(page, "tools", {"parts": [], "unread": True})
    expect(_count(page)).to_contain_text("couldn't read Fixture tools, Fixture broken")
    link = _home(page).get_by_role("link", name=re.compile("couldn't read"))
    expect(link).to_have_attribute("href", "/m/ui/modules")
    _say(page, "tools", {"parts": []})
    expect(_count(page)).to_have_text(re.compile(r"couldn't read Fixture broken\s*$"))
    # row-one, row-two, agents and log have reported nothing, and none is named.
    for title in ("Fixture one", "Fixture two", "Fixture agents", "Fixture log"):
        expect(_count(page)).not_to_contain_text(title)


# --- Home's picture, with data -----------------------------------------------------------

#: Three questions as a module sends them, at needs 20, each counted under its noun.
_QUESTIONS = {"parts": [{"text": "3 questions"}], "needs": 20, "items": [
    {"key": f"q{n}", "title": title, "words": "waits for an answer", "href": "/m/fixture/",
     "noun": {"one": "question", "many": "questions"}}
    for n, title in enumerate(["Pick a layout for Home", "Pick a colour for the strip", "Pick the panel's width"])]}
_FIGURES = {"parts": [], "figures": [
    {"label": "Claude Code", "value": 4, "harness": "claude"}, {"label": "jobs running", "value": 2}]}

#: A right section that sends a tile and three items when it is placed.
_RENDER_FEED = '''
COMPONENTS["feed"] = {"script": "feed.js", "title": "Fixture feed", "doc": "The feed's items",
                      "contract": 1, "place": "block", "panel": "right", "icon": "start", "order": 10}
'''
_RENDER_FEED_JS = """customElements.define("moxi-fixture-feed", class extends HTMLElement {
  connectedCallback() {
    const at = (minutes) => new Date(Date.now() - minutes * 60000).toISOString();
    this.dispatchEvent(new CustomEvent("moxi-panel-feed", {bubbles: true, composed: true, detail: {
      tiles: [{key: "live", label: "Live", count: 2, words: "builds", opens: "live"}],
      items: [
        {key: "b4", at: at(4), kind: "build", title: "round B4", words: "handed in"},
        {key: "l1", at: at(12), kind: "launch", title: "planner", words: "launched", harness: "claude"},
        {key: "b2", at: at(50), kind: "landing", title: "round B2", words: "landed by the queue"}]}}));
  }
});
"""

#: A kind of pin, `round`, whose block draws each pin's row from the things below; a key
#: it doesn't have reports `gone`.
_RENDER_PINS = '''
COMPONENTS["pins"] = {"script": "pins.js", "title": "Fixture rounds", "doc": "A pinned round",
                      "contract": 1, "place": "block", "pin_kind": "round", "icon": "round",
                      "attributes": {"key": {"type": "string", "doc": "the round's key"},
                                     "find": {"type": "string", "doc": "the text to find rounds by"}}}
'''
_LONG_ROUND = "orchard-demo/" + "a-round-name-that-runs-on-without-a-break-" * 3
#: Five pins: a mark of each state colour and a running one, a count waiting on you, one
#: long name, and one the block can't find.
_RENDER_ROUNDS = [
    {"key": "orchard-demo/login-rework", "label": "Login rework", "mark": "yours", "count": 2, "waits": True,
     "words": "2 questions waiting on you"},
    {"key": "orchard-demo/harvest-view", "label": "Harvest view", "mark": "running", "words": "building"},
    {"key": "orchard-demo/seed-catalog", "label": "Seed catalog", "mark": "done", "words": "landed"},
    {"key": "long", "label": _LONG_ROUND, "mark": "failed", "words": "sent back"},
]
_RENDER_PINS_JS = """const things = %s;
customElements.define("moxi-fixture-pins", class extends HTMLElement {
  connectedCallback() {
    const key = this.getAttribute("key");
    const root = this.shadowRoot ?? this.attachShadow({mode: "open"});
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(`:host { display: block; font-size: 14px; line-height: 20px; }
      .name { overflow-wrap: anywhere; } moxi-ui-mark { margin-right: 6px; }
      .fact { display: block; color: var(--moxi-text-dim); font-size: 13px; line-height: 18px; }`);
    root.adoptedStyleSheets = [sheet];
    const thing = things.find((item) => item.key === key);
    const send = (detail) => this.dispatchEvent(new CustomEvent("moxi-pin-state", {bubbles: true, composed: true, detail}));
    if (key === null) return;
    if (thing === undefined) {
      send({gone: true});
      return;
    }
    const mark = document.createElement("moxi-ui-mark");
    mark.setAttribute("plain", "");
    mark.setAttribute("state", thing.mark);
    const name = document.createElement("span");
    name.className = "name";
    name.append(document.createTextNode(thing.label));
    const fact = document.createElement("span");
    fact.className = "fact";
    fact.append(document.createTextNode(thing.words));
    root.replaceChildren(mark, name, fact);
    send(thing);
  }
});
"""


@pytest.fixture(scope="module")
def render_shell(ui_shells, tmp_path_factory):
    """The desk's sections filled: the tools figures, three questions at needs 20, a right
    section with its tile and items, and five pins of the fixture's kind on the left."""
    site = fixture_kit.install(tmp_path_factory.mktemp("render-site"), main=True)
    target = site / "moxi_fixture"
    with (target / "module.py").open("a") as fh:
        fh.write(DESK.split('COMPONENTS["broken"]')[0] + _RENDER_FEED + _RENDER_PINS)
    rows = target / "web" / "rows.js"
    reports = {"row-two": _QUESTIONS, "tools": _FIGURES}
    rows.write_text(f"window.moxiFixtureRows = {json.dumps(reports)};\n" + rows.read_text())
    for name in ("agents", "log", "tools"):
        (target / "web" / f"{name}.js").write_text(
            f'import {{ defineRow }} from "./rows.js";\n\ndefineRow("{name}");\n')
    (target / "web" / "feed.js").write_text(_RENDER_FEED_JS)
    (target / "web" / "pins.js").write_text(_RENDER_PINS_JS % json.dumps(_RENDER_ROUNDS))
    shell = ui_shells(site=[site], leave_out=_others())
    session = shell.session()
    for thing in [*_RENDER_ROUNDS, {"key": "gone", "label": "Retired garden calendar"}]:
        status, _ = session.post("/m/ui/api/pin", {"act": "add", "kind": "round", "key": thing["key"],
                                                   "label": thing["label"]})
        assert status == 200
    return shell


@pytest.mark.render
@pytest.mark.timeout(300, method="thread")
def test_home_at_the_desk_with_its_count_its_sections_and_the_right_side(render_shell, ui_contexts, ui_render):
    page = ui_contexts(render_shell, viewport={"width": 1440, "height": 900}).pages[0]
    page.evaluate("""() => localStorage.setItem("moxi-ui-panels",
      JSON.stringify({left: {open: true, width: 280}, right: {open: true, width: 340}}))""")
    page.reload()
    expect(_home(page).get_by_role("button", name="3 need you")).to_be_visible()
    expect(page.locator('#moxi-side-right .moxi-tile[data-tile="ui:needs"] .moxi-tile-figure')).to_have_text("3")
    expect(page.locator("#moxi-side-right .moxi-tile")).to_have_count(2)
    expect(page.locator("#moxi-side-left .moxi-pinned-row")).to_have_count(5)
    expect(page.locator("#moxi-side-left .moxi-pinned-row").get_by_text("not found", exact=True)).to_be_visible()
    ui_render(page, module="ui", fixed_text=True)
