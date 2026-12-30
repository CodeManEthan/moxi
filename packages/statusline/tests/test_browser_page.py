"""statusline's page in a browser, through a real shell that starts its real page server:
the contract check, the 360 px width check, the kit's frame with the title as the page's
one level-1 heading, Save and Discard in the header only while the draft has changes, a
page that never settles before its first preview is drawn, no text cut at any width, and
a move that changes the preview and leaves the saved config alone until Save."""

from __future__ import annotations

import re
import sys

import pytest
from playwright.sync_api import expect

press = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed").press

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the status line runs on Linux only here")]


@pytest.fixture
def shell(ui_shell):
    """The module's shell, its statusline config written fresh for each test."""
    path = ui_shell.config_file("statusline")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('show = ["model", "effort"]\nseparator = " / "\ncolor = false\n')
    return ui_shell


def open_page(page):
    page.goto("/m/statusline/")
    panel = page.locator("#moxi-panel > moxi-statusline-page")
    expect(panel.locator("div[data-state]")).to_have_attribute("data-state", "up")
    return panel


def test_the_page_keeps_the_contract(shell, ui_page, ui_component_check):
    check = ui_component_check(ui_page, "statusline", "page")
    assert check.element == "moxi-statusline-page"
    assert any("/m/statusline/api/state" in url for url in check.requests), check.requests


def test_the_page_fits_a_phone(shell, ui_page, ui_width_check):
    ui_width_check(ui_page, module="statusline")
    panel = ui_page.locator("#moxi-panel > moxi-statusline-page")
    expect(panel.locator("pre.line")).to_have_text("Sample / high")
    # With unsaved changes the draft's bar shows, and the page still fits.
    panel.get_by_role("button", name="Move Effort level up").click()
    expect(panel.get_by_role("button", name="Save")).to_be_visible()
    ui_width_check(ui_page)


def test_a_move_changes_the_preview_and_the_config_only_on_save(shell, ui_page):
    path = shell.config_file("statusline")
    saved = path.read_bytes()
    panel = open_page(ui_page)
    line = panel.locator("pre.line")
    expect(line).to_have_text("Sample / high")
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)
    expect(panel.locator("li[data-item]").first).to_have_attribute("data-item", "model")

    panel.get_by_role("button", name="Move Effort level up").click()
    expect(line).to_have_text("high / Sample")
    expect(panel.locator("[data-count]")).to_have_text("1 setting changed")
    expect(panel.get_by_role("button", name="Use Moxi's line")).to_be_disabled()
    expect(panel.locator("[data-held]")).to_have_text("Save or discard first")
    assert path.read_bytes() == saved

    panel.get_by_role("button", name="Save").click()
    expect(panel.locator("[data-message=ok]")).to_contain_text("Saved")
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)
    assert re.search(r'show = \["effort", "model"\]', path.read_text())
    expect(line).to_have_text("high / Sample")
    expect(panel.get_by_role("button", name="Use Moxi's line")).to_be_enabled()


def test_discard_gives_back_the_saved_line(shell, ui_page):
    panel = open_page(ui_page)
    line = panel.locator("pre.line")
    expect(line).to_have_text("Sample / high")
    panel.get_by_role("button", name="Move Model down").click()
    expect(line).to_have_text("high / Sample")
    panel.get_by_role("button", name="Discard").click()
    expect(line).to_have_text("Sample / high")
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)


def test_a_refused_draft_says_why(shell, ui_page):
    panel = open_page(ui_page)
    expect(panel.locator("pre.line")).to_have_text("Sample / high")
    warn = panel.get_by_role("spinbutton", name="Context turns yellow at (%)")
    warn.fill("95")
    warn.dispatch_event("change")
    expect(panel.locator("moxi-ui-notice[data-problem=draft]")).to_have_attribute(
        "summary", re.compile(r"^This draft can't be saved: .*context\.warn_at"))
    expect(panel.get_by_role("button", name="Save")).to_be_disabled()


def test_a_config_that_stops_reading_shows_the_line_claude_prints(shell, ui_page):
    panel = open_page(ui_page)
    line = panel.locator("pre.line")
    expect(line).to_have_text("Sample / high")
    shell.config_file("statusline").write_text('show = ["row", "model"]\n')
    ui_page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(panel.locator("moxi-ui-notice[data-problem=config]")).to_have_attribute(
        "summary", re.compile("can't be read"))
    expect(line).to_have_text("config?")
    expect(line).to_have_attribute("data-state", "unreadable")
    expect(panel.locator("[data-note]")).to_have_text(
        "Claude Code's line shows this until the saved config can be read.")


def test_the_page_stands_in_the_kits_frame_with_its_title_the_one_level_1_heading(shell, ui_page):
    ui_page.set_viewport_size({"width": 1440, "height": 900})
    panel = open_page(ui_page)
    expect(panel.locator("pre.line")).to_have_text("Sample / high")
    expect(panel.locator(".moxi-page")).to_have_css("max-width", "1200px")
    expect(panel.get_by_role("heading", level=1)).to_have_count(1)
    expect(panel.get_by_role("heading", level=1)).to_have_text("Status line")
    # The summary counts the items, each number in the text colour, the sentence under it.
    expect(panel.locator('[data-line="summary"]')).to_have_text(re.compile(r"^2 items on the line · \d+ off$"))
    expect(panel.locator('[data-line="summary"] b').first).to_have_text("2")
    expect(panel.locator(".lede")).to_have_text(re.compile(r"^The line Claude Code shows under its prompt: "))
    # Four sections in order, each a heading over one box, 32 px apart.
    sections = panel.locator("section.moxi-section")
    expect(sections.locator("h2")).to_have_text(["Preview", "The line", "Options", "Claude Code's status line"])
    assert sections.evaluate_all("(all) => all.map((one) => one.querySelectorAll(':scope > .moxi-box').length)") == [
        1, 1, 1, 1]
    gaps = sections.evaluate_all("""(all) => all.slice(1).map((one, i) =>
      Math.round(one.getBoundingClientRect().top - all[i].getBoundingClientRect().bottom))""")
    assert gaps == [32, 32, 32], gaps
    # The line's box: three heading rows with their counts, each base field one line (a
    # module's summary is its own text, which wraps).
    lists = panel.locator('section[data-part="lists"] .moxi-group')
    expect(lists.locator("h3")).to_have_text(["Row 1", "Row 2", "Off"])
    expect(lists.locator('[data-line="count"]').first).to_have_text("2")
    expect(panel.locator('ul[data-list="row1"] > li')).to_have_count(2)
    heights = panel.locator("li[data-item]:has(code)").evaluate_all(
        "(items) => items.map((item) => item.getBoundingClientRect().height)")
    assert max(heights) <= 41, heights


def test_save_and_discard_stand_in_the_header_only_while_the_draft_has_changes(shell, ui_page):
    panel = open_page(ui_page)
    header = panel.locator('[data-part="header"]')
    expect(panel.locator("pre.line")).to_have_text("Sample / high")
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)
    expect(panel.get_by_role("button", name="Discard")).to_have_count(0)
    panel.get_by_role("button", name="Move Effort level up").click()
    expect(header.get_by_role("button", name="Save")).to_be_visible()
    expect(header.get_by_role("button", name="Discard")).to_be_visible()
    expect(header.locator("[data-count]")).to_have_text("1 setting changed")
    # Save is the page's one primary button; nothing else carries them.
    expect(panel.locator(".moxi-primary")).to_have_count(1)
    expect(panel.get_by_role("button", name="Save")).to_have_count(1)
    header.get_by_role("button", name="Discard").click()
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)
    expect(panel.get_by_role("button", name="Discard")).to_have_count(0)
    # What Save answered stands right under the header, with the done mark.
    panel.get_by_role("button", name="Move Effort level up").click()
    header.get_by_role("button", name="Save").click()
    answer = panel.locator("[data-message=ok]")
    expect(answer).to_contain_text("Saved")
    expect(answer.locator('moxi-ui-mark[state="done"]')).to_have_count(1)
    assert answer.evaluate("(node) => node.previousElementSibling.dataset.part") == "header"


def held_route(page, held, count=1):
    """The last of `count` routes the page's requests have put in `held`, waited for."""
    for _ in range(100):
        if len(held) >= count:
            return held[count - 1]
        page.wait_for_timeout(100)
    raise AssertionError(f"the page never made request {count}")


def test_saved_stands_when_the_preview_asked_before_the_save_is_answered_after_it(shell, ui_page):
    panel = open_page(ui_page)
    line = panel.locator("pre.line")
    expect(line).to_have_text("Sample / high")
    previews, saves, reads, flowing = [], [], [], []

    def preview(route):
        if flowing:
            route.continue_()
        else:
            previews.append(route)

    ui_page.route("**/m/statusline/api/preview", preview)
    ui_page.route("**/m/statusline/api/save", lambda route: saves.append(route))
    ui_page.route("**/m/statusline/api/state", lambda route: reads.append(route))
    # The move's preview is on its way when Save is pressed.
    panel.get_by_role("button", name="Move Effort level up").click()
    moved = held_route(ui_page, previews)
    panel.get_by_role("button", name="Save").click()
    # The page server writes the save, then reads the move's preview: its base is the file
    # as it was, so the answer is a 409, and it reaches the page before the save's does.
    saved = held_route(ui_page, saves).fetch()
    assert saved.status == 200
    moved.continue_()
    read = held_route(ui_page, reads)
    held_route(ui_page, saves).fulfill(response=saved)
    answer = panel.locator("[data-message=ok]")
    expect(answer).to_contain_text("Saved")
    # The read the 409 started is answered last, and the previews after it.
    with ui_page.expect_response("**/m/statusline/api/state"):
        read.continue_()
    flowing.append(True)
    for route in previews[1:]:
        route.continue_()
    expect(line).to_have_text("high / Sample")
    expect(answer).to_contain_text("Saved")
    expect(panel.locator("[data-message=warn]")).to_have_count(0)
    expect(panel.get_by_role("button", name="Save")).to_have_count(0)


#: Each time the page root's reading mark goes away, whether the page is placed and whether
#: its preview is drawn then.
SETTLES = """(() => {
  window.settles = [];
  new MutationObserver((changes) => {
    for (const change of changes) {
      const root = change.target;
      if (root.id !== "moxi-panel" || root.hasAttribute("data-reading")) continue;
      const page = root.querySelector("moxi-statusline-page");
      const line = page?.shadowRoot?.querySelector("pre.line");
      window.settles.push({ placed: page != null, drawn: (line?.textContent ?? "") !== "" });
    }
  }).observe(document, { subtree: true, attributes: true, attributeFilter: ["data-reading"] });
})();"""


def test_the_page_never_settles_before_its_first_preview_is_drawn(shell, ui_page):
    held = []
    ui_page.add_init_script(SETTLES)
    ui_page.route("**/m/statusline/api/preview", lambda route: held.append(route))
    ui_page.goto("/m/statusline/")
    panel = ui_page.locator("#moxi-panel > moxi-statusline-page")
    expect(panel.locator("div[data-state]")).to_have_attribute("data-state", "up")
    # The config is read and drawn; its preview's answer is held, and the root still counts it.
    for _ in range(50):
        if held:
            break
        ui_page.wait_for_timeout(100)
    assert held, "the page never asked for its preview"
    ui_page.wait_for_timeout(500)
    expect(panel.locator("pre.line")).to_have_text("")
    expect(ui_page.locator("#moxi-panel")).to_have_attribute("data-reading", re.compile(r"^\d+$"))
    held[0].continue_()
    expect(panel.locator("pre.line")).to_have_text("Sample / high")
    expect(ui_page.locator("#moxi-panel")).not_to_have_attribute("data-reading", re.compile("."))
    settles = ui_page.evaluate("() => window.settles")
    assert [one for one in settles if one["placed"] and not one["drawn"]] == [], settles
    assert any(one["placed"] and one["drawn"] for one in settles), settles


@pytest.fixture
def busy_line(ui_shell):
    """The shell's statusline config with items on both rows, a long separator, and the rest
    off."""
    path = ui_shell.config_file("statusline")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('show = ["dir", "model", "effort", "context", "row", "branch", "cost"]\n'
                    'separator = " ~~ a-separator-long-enough-to-wrap-the-preview-line-at-every-width ~~ "\n'
                    "color = true\n")
    return ui_shell


def test_no_text_is_cut_with_a_long_preview_line_and_a_changed_draft(busy_line, ui_page, ui_clip_check):
    panel = open_page(ui_page)
    expect(panel.locator("pre.line")).to_contain_text("a-separator-long-enough")
    panel.get_by_role("button", name="Move Model up").click()
    header = panel.locator('[data-part="header"]')
    expect(header.get_by_role("button", name="Save")).to_be_visible()
    ui_clip_check(ui_page)
    # The draft outlasts the check, its acts still in the header.
    expect(header.get_by_role("button", name="Save")).to_be_visible()


# The Status line page's render test: items on both rows, some off, and a changed draft.
@pytest.mark.render
@pytest.mark.timeout(600, method="thread")
def test_items_on_both_rows_and_a_changed_draft_cut_off_no_text_at_any_width(busy_line, ui_contexts,
                                                                           ui_render):
    page = ui_contexts(busy_line, viewport={"width": 1280, "height": 900}).pages[0]
    panel = open_page(page)
    expect(panel.locator('ul[data-list="row2"] > li')).to_have_count(2)
    expect(panel.locator('ul[data-list="off"] > li').first).to_be_visible()
    # The preview line stands above the lists: once it is drawn, nothing moves the button
    # between the press and its release.
    expect(panel.locator("pre.line")).to_contain_text("a-separator-long-enough")
    press(panel.get_by_role("button", name="Move Model up"))
    expect(panel.locator('[data-part="header"] [data-count]')).to_have_text("1 setting changed")
    expect(panel.locator('[data-line="summary"]')).to_have_text(re.compile(r"^6 items on the line · \d+ off$"))
    ui_render(page, module="statusline", fixed_text=True)
