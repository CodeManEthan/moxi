"""The price form of usage's page in a browser, through a real shell that starts usage's
real page server: `Add a price for it` on Prices and `Price it` on Overview open it for the
model with no price, and with two such models each line under Overview's one notice
opens it for its own; `Fill with …'s prices` and the select of the range's other priced
models fill its boxes and save nothing; a refusal shows the server's words under the box
they name, and a config changed since it was read shows its words under the form; and a
save writes the row, after which Prices shows the model priced by your row and Overview no
longer says it needs a look.

The tests that save nothing share one shell, which they leave as they found it, so they hold
under pytest-xdist in any order. The save has a shell of its own.
"""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

from tab_shells import HAIKU, SESSIONS, SONNET, UNPRICED, open_tab, run, seed_shell, view_of

_browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")
fetch_read = _browser.fetch_read

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="usage's page is checked in a browser on Linux; the "
                                        "Windows and macOS runs are owed")]

#: A second model with no price, which a test adds to the models answer.
OTHER_UNPRICED = "acme-small-2"
BOXES = ("Input", "Cache read", "Cache write, 5 min", "Cache write, 1 h", "Output")
#: Prints the path of usage's config file in the environment it runs in.
CONFIG_FILE = "from moxi.paths import Layout; print(Layout('usage').config_file())"
#: How long a test waits for a route it holds to reach its handler.
HELD_MS = 10_000


@pytest.fixture(scope="module")
def shell(ui_shells, ui_shell_options):
    return seed_shell(ui_shells, SESSIONS, **ui_shell_options)


@pytest.fixture
def page(shell, ui_contexts):
    return ui_contexts(shell).pages[0]


def config_text(shell) -> str | None:
    """usage's config file in `shell`'s environment, or None while there is none."""
    path = run(shell, sys.executable, "-c", CONFIG_FILE).strip()
    done = run(shell, sys.executable, "-c",
               "import pathlib, sys; p = pathlib.Path(sys.argv[1]); "
               "print(p.read_text() if p.exists() else '<none>', end='')", path)
    return None if done == "<none>" else done


def prices(page):
    """Prices, once its unpriced line is drawn with its act."""
    panel = open_tab(page, "prices")
    tab = view_of(panel).locator("[data-part=prices]")
    expect(tab.locator("[data-part=unpriced-line] [data-act=add-price]")).to_be_visible()
    return panel, tab


def open_form(panel, tab):
    tab.get_by_role("button", name="Add a price for it").click()
    form = panel.get_by_role("dialog", name=f"A price for {UNPRICED}")
    expect(form).to_be_visible()
    return form


def boxes(form):
    return [form.get_by_label(name, exact=True) for name in BOXES]


def test_add_a_price_opens_the_form_for_the_model_with_no_price(page, shell):
    panel, tab = prices(page)
    before = config_text(shell)
    form = open_form(panel, tab)
    expect(form.get_by_role("heading")).to_have_text(f"A price for {UNPRICED}")
    expect(form).to_contain_text("Dollars per million tokens. Your row is kept apart from the shipped table")
    for box in boxes(form):
        expect(box).to_have_value("")
    expect(boxes(form)[0]).to_be_focused()
    expect(form.get_by_role("button", name=f"Fill with {SONNET}'s prices")).to_be_visible()
    other = form.get_by_role("combobox", name="Fill with another model's prices")
    expect(other.locator("option")).to_have_text(["Another model…", HAIKU])
    expect(form.get_by_role("button", name="Save the price")).to_be_visible()
    form.get_by_role("button", name="Cancel").click()
    expect(form).to_have_count(0)
    expect(tab.get_by_role("button", name="Add a price for it")).to_be_focused()
    assert config_text(shell) == before


def until_held(page, held: list) -> None:
    """Waits, inside Playwright's calls so its route handlers run, until `held` holds a route."""
    for _ in range(HELD_MS // 50):
        if held:
            return
        page.wait_for_timeout(50)
    raise AssertionError("the limits read was not held")


@pytest.mark.parametrize("up", ["where it went down", "dragged off", "on a disabled act"])
def test_a_press_on_add_a_price_that_straddles_the_limits_answer(page, up):
    """The limits answer draws the band above the strip, so the act moves down under a press
    that went down on it before the answer. Coming up where it went down opens the form, and
    the act and what is around it hear one click; dragged off the act's old box first, or on
    an act disabled since, nothing."""
    held: list = []
    limits = re.compile(r".*/m/usage/api/limits$")
    page.route(limits, lambda route: held.append(route))
    panel, tab = prices(page)
    until_held(page, held)
    act = tab.get_by_role("button", name="Add a price for it")
    act.evaluate("""act => {
      window.__clicks = 0; window.__around = 0;
      act.addEventListener('click', () => { window.__clicks += 1; });
      document.addEventListener('click', () => { window.__around += 1; });
    }""")
    box = act.bounding_box()
    assert box is not None
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()

    for route in held:
        route.continue_()
    page.unroute(limits)
    expect(panel.locator("[data-part=band]")).to_be_visible()
    moved = act.bounding_box()
    assert moved is not None and moved["y"] >= box["y"] + box["height"], (box, moved)

    form = panel.get_by_role("dialog", name=f"A price for {UNPRICED}")
    if up == "dragged off":
        page.mouse.move(x, box["y"] - box["height"])
        page.mouse.up()
        assert page.evaluate("window.__clicks") == 0
        expect(form).to_have_count(0)
        return
    if up == "on a disabled act":
        act.evaluate("act => { act.disabled = true; }")
        page.mouse.up()
        assert page.evaluate("window.__clicks") == 0
        expect(form).to_have_count(0)
        act.evaluate("act => { act.disabled = false; }")
        return
    page.mouse.up()
    expect(form).to_be_visible()
    expect(boxes(form)[0]).to_be_focused()
    assert page.evaluate("[window.__clicks, window.__around]") == [1, 1]


def test_fill_puts_a_priced_models_prices_in_the_boxes_and_saves_nothing(page, shell):
    panel, tab = prices(page)
    before = config_text(shell)
    haiku = tab.locator(f'[data-part=rate-rows] tr[data-rate^="{HAIKU}|"] td.moxi-num')
    expect(haiku).to_have_count(5)
    # The rates table's order is Input, Cache read, Write 5 min, Write 1 h, Output, as the boxes'.
    haiku_prices = haiku.all_inner_texts()
    form = open_form(panel, tab)
    form.get_by_role("button", name=f"Fill with {SONNET}'s prices").click()
    for box, value in zip(boxes(form), ["3", "0.3", "3.75", "6", "15"]):
        expect(box).to_have_value(value)
    form.get_by_role("combobox", name="Fill with another model's prices").select_option(HAIKU)
    for box, value in zip(boxes(form), haiku_prices):
        expect(box).to_have_value(value)
    page.keyboard.press("Escape")
    expect(form).to_have_count(0)
    expect(tab.locator("[data-part=unpriced]")).to_have_attribute("summary", f"{UNPRICED} has no price")
    assert config_text(shell) == before


def test_a_refused_price_shows_the_servers_words_under_its_box(page, shell):
    panel, tab = prices(page)
    before = config_text(shell)
    form = open_form(panel, tab)
    first, *_rest, last = boxes(form)
    for box, value in zip(boxes(form), ["-1", "0.1", "1", "2", "2"]):
        box.fill(value)
    form.get_by_role("button", name="Save the price").click()
    field = form.locator('moxi-ui-form .field[data-name="Input"]')
    expect(field.get_by_role("status")).to_have_text("Input must be a number of 0 or more")
    expect(first).to_have_attribute("aria-invalid", "true")
    expect(form).to_be_visible()
    expect(first).to_have_value("-1")
    assert config_text(shell) == before


def test_a_config_changed_since_it_was_read_shows_its_words_under_the_form(page, shell):
    panel, tab = prices(page)
    before = config_text(shell)
    page.route(re.compile(r"/m/usage/api/model-price(\?|$)"),
               lambda route: route.fulfill(status=409, json={"conflict": "the config changed; try again"}))
    form = open_form(panel, tab)
    form.get_by_role("button", name=f"Fill with {SONNET}'s prices").click()
    expect(boxes(form)[0]).to_have_value("3")
    form.get_by_role("button", name="Save the price").click()
    line = form.get_by_role("alert")
    expect(line).to_have_attribute("data-part", "price-line")
    expect(line.locator("moxi-ui-notice")).to_have_attribute("kind", "failure")
    expect(line.locator("moxi-ui-notice")).to_have_attribute("summary", "the config changed; try again")
    expect(boxes(form)[0]).to_have_value("3")
    assert config_text(shell) == before


def test_a_save_with_a_box_left_empty_is_refused_under_the_form(page, shell):
    panel, tab = prices(page)
    before = config_text(shell)
    form = open_form(panel, tab)
    form_boxes = boxes(form)
    form_boxes[0].fill("1.5")
    form_boxes[-1].fill("7")
    form.get_by_role("button", name="Save the price").click()
    expect(form.locator("[data-part=price-line] moxi-ui-notice")).to_have_attribute(
        "summary", "Every box needs a number. Use 0 for a class the model never bills.")
    expect(form).to_be_visible()
    assert config_text(shell) == before


def test_the_price_form_opens_at_a_phone_width(shell, ui_contexts, ui_width_check):
    phone = ui_contexts(shell, viewport={"width": 390, "height": 844}).pages[0]
    panel, tab = prices(phone)
    form = open_form(panel, tab)
    expect(form).to_be_visible()
    for box in boxes(form):
        expect(box).to_be_visible()
    expect(form.get_by_role("button", name=f"Fill with {SONNET}'s prices")).to_be_visible()
    expect(form.get_by_role("combobox", name="Fill with another model's prices")).to_be_visible()
    expect(form.get_by_role("button", name="Save the price")).to_be_visible()
    drawn = form.bounding_box()
    assert drawn is not None and drawn["x"] >= -0.5 and drawn["x"] + drawn["width"] <= 390.5, drawn
    ui_width_check(phone, width=390, height=844)


def test_price_it_on_overview_opens_prices_with_the_form(page):
    panel = open_tab(page)
    look = view_of(panel).locator(f'[data-group=looks] [data-unpriced="{UNPRICED}"]')
    look.get_by_role("button", name="Price it").click()
    expect(panel.get_by_role("tab", name=re.compile(r"^Prices"))).to_have_attribute("aria-selected", "true")
    form = panel.get_by_role("dialog", name=f"A price for {UNPRICED}")
    expect(form).to_be_visible()
    expect(boxes(form)[0]).to_be_focused()
    # Another tab closes the form.
    panel.get_by_role("tab", name="Overview").click()
    expect(form).to_have_count(0)


def test_two_models_with_no_price_are_one_notice_each_with_price_it_for_its_own(page):
    """With a second unpriced model in the answer, Overview draws one notice for both and
    a line for each under it, each with its own `Price it`; the second's opens the form for
    the second model."""
    def two_models(route):
        answer = fetch_read(route)
        body = answer.json()
        row = {**next(one for one in body["rows"] if one["model"] == UNPRICED), "model": OTHER_UNPRICED,
               "unpriced_tokens": 2_000_000}
        body["rows"].append(row)
        body["unpriced_models"] = sorted([*body["unpriced_models"], OTHER_UNPRICED])
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/models\?"), two_models)
    panel = open_tab(page)
    looks = view_of(panel).locator("[data-group=looks]")
    notice = looks.locator("moxi-ui-notice")
    expect(notice).to_have_count(1)
    expect(notice).to_have_attribute("summary", "2 models have no price")
    expect(notice).to_have_attribute("cause", 'Their tokens in the last 30 days count as $0, so 30-day totals read "at least".')
    lines = looks.locator("[data-unpriced]")
    expect(lines).to_have_count(2)
    other = looks.locator(f'[data-unpriced="{OTHER_UNPRICED}"]')
    expect(other).to_contain_text(f"{OTHER_UNPRICED}2.00M tokens")
    buttons = looks.get_by_role("button", name="Price it")
    expect(buttons).to_have_count(2)
    for at in range(2):
        expect(buttons.nth(at)).to_be_visible()
    # The lines stand outside the notice's folded detail.
    expect(notice.locator("[slot=detail]")).to_have_count(0)
    other.get_by_role("button", name="Price it").click()
    expect(panel.get_by_role("dialog", name=f"A price for {OTHER_UNPRICED}")).to_be_visible()


def test_two_models_with_no_price_are_one_notice_on_prices_each_with_its_own_act(page):
    """On Prices, two unpriced models are one waiting notice that counts them, and under it
    an act for each by name; the second's opens the form for the second model."""
    def two_models(route):
        answer = fetch_read(route)
        body = answer.json()
        row = {**next(one for one in body["rows"] if one["model"] == UNPRICED), "model": OTHER_UNPRICED,
               "unpriced_tokens": 2_000_000}
        body["rows"].append(row)
        body["unpriced_models"] = sorted([*body["unpriced_models"], OTHER_UNPRICED])
        route.fulfill(response=answer, json=body)

    page.route(re.compile(r"/m/usage/api/models\?"), two_models)
    panel = open_tab(page, "prices")
    line = view_of(panel).locator("[data-part=prices] [data-part=unpriced-line]")
    notice = line.locator("moxi-ui-notice")
    expect(notice).to_have_count(1)
    expect(notice).to_have_attribute("kind", "waiting")
    expect(notice).to_have_attribute("summary", "2 models have no price")
    acts = line.locator("[data-act=add-price]")
    expect(acts).to_have_text([f"Add a price for {name}" for name in sorted([UNPRICED, OTHER_UNPRICED])])
    line.get_by_role("button", name=f"Add a price for {OTHER_UNPRICED}").click()
    expect(panel.get_by_role("dialog", name=f"A price for {OTHER_UNPRICED}")).to_be_visible()


def test_a_saved_price_shows_the_model_priced_and_off_needs_a_look(ui_shells, ui_shell_options, ui_contexts):
    own = seed_shell(ui_shells, SESSIONS, **ui_shell_options)
    page = ui_contexts(own).pages[0]
    panel, tab = prices(page)
    expect(panel.get_by_role("tab", name="Prices, one model has no price")).to_be_visible()
    form = open_form(panel, tab)
    # Every class gets a price: the model's requests read from the cache, and a cache price
    # left out leaves those tokens without one.
    for box, value in zip(boxes(form), ["1.5", "0.15", "1.875", "3", "7"]):
        box.fill(value)
    form.get_by_role("button", name="Save the price").click()
    expect(form).to_have_count(0)
    expect(tab.locator("[data-part=unpriced-line]")).to_have_count(0)
    row = tab.locator(f'[data-part=rate-rows] tr[data-rate^="{UNPRICED}|"] td')
    expect(row).to_have_text([UNPRICED, "1.5", "0.15", "1.875", "3", "7", re.compile(r"^your row")])
    expect(panel.get_by_role("tab", name="Prices", exact=True)).to_be_visible()
    text = config_text(own) or ""
    assert re.search(rf'id = "{UNPRICED}"', text) and re.search(r"input = 1\.5\b", text), text
    panel.get_by_role("tab", name="Overview").click()
    expect(view_of(panel).locator("[data-group=buys]")).to_be_visible()
    expect(view_of(panel).locator("[data-group=looks]")).to_have_count(0)
