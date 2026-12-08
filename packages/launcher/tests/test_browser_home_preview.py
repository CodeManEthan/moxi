"""`Preview` in the menu of Home's button and the line for a brief a preset writes inline, in
a browser, through a real shell that starts the launcher's real page server: on a full
install, and on a small one that holds the launcher and ui alone.

The preview is the launcher's panel's own: the command, the first turn, the refusals and a
terminal launch's command to copy, ending in `Launch` while it holds a ticket and the
request is the one previewed. A brief the seat writes inline is named under the box and is
sent only after `Send it too`.

Each shell runs a fake `claude` first on its `PATH`, and the full install the fake slots in
slots' place, so no launch starts a real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from moxi import modules
from moxi_dev.testing import PROC_WAIT_S, wait_for
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="the fake harness is a script run by its #! line")]

PREVIEW = "/m/launcher/api/preview"
LAUNCH = "/m/launcher/api/launch"
BRIEF = "say the word ready"
#: The brief the seat `planner` writes inline, which the launch form never shows.
SEAT_BRIEF = "draft the plan for the week"
#: The brief the user's defaults write inline on the small install.
DEFAULT_BRIEF = "sweep the far corridor"
PRESETS = f"""\
[seat.planner]
harness = "claude"
brief = "{SEAT_BRIEF}"
"""
STALE = "What you would launch has changed since this preview. Preview again to launch it."


@pytest.fixture(scope="module")
def module_fake(tmp_path_factory):
    return kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))


@pytest.fixture(scope="module")
def harnesses(tmp_path_factory):
    """Each time arrangement's fake harness, so every run one records was made in its
    arrangement."""
    return kit.PerArrangement(lambda clock: kit.Harness(
        tmp_path_factory.mktemp(f"fake-harness-{clock}")))


@pytest.fixture
def harness(harnesses, ui_times):
    return harnesses(ui_times)


@pytest.fixture(scope="module")
def shells(ui_shells, module_fake, harnesses):
    """In each time arrangement, the full install started with that arrangement's fake
    harness first on `PATH`, with the seat `planner` and its inline brief."""
    def make(clock):
        module_fake.script(placed=2, slots=kit.free(2, 3))
        with kit.first_on_path(harnesses.of(clock).bin):
            shell = ui_shells(**module_fake.options())
        file = presets.path(env=shell.env)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(PRESETS)
        return shell
    return kit.PerArrangement(make)


@pytest.fixture
def shell(shells, ui_times):
    return shells(ui_times)


@pytest.fixture
def page(shell, module_fake, ui_times, ui_contexts):
    module_fake.script(placed=2, slots=kit.free(2, 3))
    kit.fresh_place(shell)
    return ui_times.context(shell).pages[0]


def install(base: Path) -> dict[str, Any]:
    """The shell options of an install holding the core, ui and the launcher: every other
    module left out of the shell's list and not importable in any process it starts."""
    gone = [found.name for found in modules.scan() if found.name not in ("ui", "launcher")]
    return {"site": [str(kit.left_out(base, *gone))], "leave_out": gone}


@pytest.fixture(scope="module")
def small_shells(ui_shells, harnesses, tmp_path_factory):
    """In each time arrangement, the small install started with that arrangement's fake
    harness first on `PATH`, with the user's defaults writing a brief inline."""
    def make(clock):
        with kit.first_on_path(harnesses.of(clock).bin):
            shell = ui_shells(**install(tmp_path_factory.mktemp("small-install")))
        file = presets.path(env=shell.env)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f'[defaults]\nbrief = "{DEFAULT_BRIEF}"\n')
        return shell
    return kit.PerArrangement(make)


@pytest.fixture
def small_shell(small_shells, ui_times):
    return small_shells(ui_times)


@pytest.fixture
def small_page(small_shell, ui_times, ui_contexts):
    kit.fresh_place(small_shell)
    return ui_times.context(small_shell).pages[0]


def open_run(piece):
    piece.locator(".more").click()
    menu = piece.locator('[data-menu="run"]')
    expect(menu).to_be_visible()
    return menu


def pick_run(piece, lead: str) -> None:
    open_run(piece).locator(f'button[data-run="{lead}"]').click()
    expect(piece.locator('[data-menu="run"]')).to_have_count(0)


def preview(page, piece) -> tuple[dict, Any]:
    """`Preview` picked in the button's menu: the body it sent, and the preview drawn."""
    # A dim row until the button can launch, which ignores a click: wait for the button.
    entry = open_run(piece).locator('button[data-act="preview"]')
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        entry.click()
    shown = piece.locator('.shown [data-part="preview"]')
    expect(shown).to_be_visible()
    return json.loads(sent.value.post_data), shown


def press(page, piece) -> dict:
    expect(piece.locator(".split .go")).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator(".split .go").click()
    return json.loads(sent.value.post_data)


def ran(harness, words: str) -> list[str]:
    [run] = wait_for(lambda: [run for run in harness.runs() if words in " ".join(run["argv"])],
                     PROC_WAIT_S, what=f"the fake harness's run with {words!r}")
    return run["argv"]


def newest(shell) -> str | None:
    """The request id of the shell's newest launch, places seeded ahead of the clock aside;
    None before the first."""
    try:
        return kit.newest_launch(shell).request_id
    except IndexError:
        return None


def line(piece):
    return piece.locator('[data-line="inline-brief"]')


def pick_planner(piece) -> None:
    piece.locator('.where [data-item="seat-preset"] button.pre').click()
    piece.locator('[data-menu="seats"] .pr[data-preset="seat:planner"]').click()
    expect(line(piece)).to_be_visible()


# --- the full install -----------------------------------------------------------------------

def test_preview_is_the_menus_last_entry_and_previews_what_a_press_would_send(page, shell, ui_times):
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    pick_run(piece, "Headless")
    menu = open_run(piece)
    expect(menu.locator(".row").last).to_have_attribute("data-act", "preview")
    expect(menu.locator('[data-act="preview"]')).to_have_text(re.compile(r"^Preview\s*shows what it runs, without launching$"))
    page.keyboard.press("Escape")
    before = newest(shell)
    with page.expect_response(lambda answer: answer.url.endswith(PREVIEW)) as answered:
        sent, shown = preview(page, piece)
    assert sent["values"]["target"] == "headless" and sent["values"]["brief"] == BRIEF, sent
    # Until when it can be launched, in the shown zone and clock.
    expires = answered.value.json()["expires_at"]
    expect(shown.locator("p.dim", has_text="can be launched until")).to_have_text(
        f"This preview can be launched until {kit.moment_text(expires, ui_times)}.")
    ui_times.check(piece)
    expect(shown).to_have_attribute("data-target", "headless")
    expect(shown.locator('[data-field="argv"]')).to_contain_text(BRIEF)
    expect(shown.locator(".refused")).to_have_count(0)
    expect(shown.locator('button[data-action="launch"]')).to_be_enabled()
    # A preview launches nothing, and the box keeps its text.
    assert newest(shell) == before
    expect(piece.locator("textarea")).to_have_value(BRIEF)
    # The button would send the same request.
    go = piece.locator(".split .go")
    expect(go).to_be_enabled()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as again:
        page.route(f"**{PREVIEW}", lambda route: route.fulfill(status=500, body="{}"))
        go.press("Enter")
    page.unroute(f"**{PREVIEW}")
    assert json.loads(again.value.post_data) == sent
    # The press takes the preview away.
    expect(piece.locator('[data-part="preview"]')).to_have_count(0)


def test_launch_under_a_preview_launches_with_its_ticket_and_leaves_a_presss_lines(page, shell, harness, ui_times):
    piece = kit.open_home(page)
    words = "launch this one from its preview"
    piece.locator("textarea").fill(words)
    pick_run(piece, "Headless")
    _, shown = preview(page, piece)
    with page.expect_request(lambda request: request.url.endswith(LAUNCH)) as sent:
        shown.locator('button[data-action="launch"]').click()
    assert json.loads(sent.value.post_data)["ticket"], sent.value.post_data
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Started headless · "))
    expect(piece.locator('.said [data-line="started"]')).to_have_text(
        kit.started_line(shell, ui_times, "Started headless"))
    ui_times.check(piece)
    expect(piece.locator('[data-part="preview"]')).to_have_count(0)
    expect(piece.locator("textarea")).to_have_value("")
    assert ran(harness, words)[1] == "-p"
    assert kit.newest_launch(shell).brief == words


def test_a_terminal_launch_previews_its_command_to_copy_and_no_launch(page, shell, ui_times):
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    pick_run(piece, "Your terminal")
    before = newest(shell)
    _, shown = preview(page, piece)
    expect(shown).to_have_attribute("data-target", "terminal")
    expect(shown.locator('[data-copy="preview"]')).to_have_text(re.compile(r"^moxi launcher run "))
    expect(shown.locator('button[data-action="copy"]')).to_be_visible()
    expect(shown.locator('button[data-action="launch"]')).to_have_count(0)
    ui_times.check(piece)
    assert newest(shell) == before


def test_a_refused_preview_lists_why_and_a_changed_request_asks_for_another(page, ui_times):
    piece = kit.open_home(page)
    pick_run(piece, "Headless")
    _, shown = preview(page, piece)
    expect(shown.locator('.refused li[data-code="no-brief"]')).to_be_visible()
    expect(shown.locator('button[data-action="launch"]')).to_have_count(0)
    piece.locator("textarea").fill(BRIEF)
    _, shown = preview(page, piece)
    expect(shown.locator('button[data-action="launch"]')).to_be_visible()
    ui_times.check(piece)
    # An edit after the preview: the request is no longer the one previewed.
    piece.locator("textarea").press_sequentially("!")
    expect(shown.locator('[data-line="stale"]')).to_have_text(STALE)
    expect(shown.locator('button[data-action="launch"]')).to_have_count(0)
    # So is another place for the launch.
    piece.locator("textarea").fill(BRIEF)
    expect(shown.locator('button[data-action="launch"]')).to_be_visible()
    pick_run(piece, "Slot 3")
    expect(shown.locator('[data-line="stale"]')).to_be_visible()
    ui_times.check(piece)


def test_a_seats_inline_brief_is_named_and_sent_only_after_send_it_too(page, shell, harness, ui_times):
    piece = kit.open_home(page)
    pick_planner(piece)
    expect(line(piece)).to_have_text(re.compile(r"^Seat planner's brief is not sent\s*Send it too$"))
    pick_run(piece, "Headless")
    sent, shown = preview(page, piece)
    assert "brief" in sent["leave_out"], sent
    expect(shown.locator('.refused li[data-code="no-brief"]')).to_be_visible()
    line(piece).get_by_role("button", name="Send it too").click()
    expect(line(piece)).to_have_text(re.compile(r"^Seat planner's brief is sent\s*Don't send it$"))
    # The preview made before the choice is no longer the request.
    expect(shown.locator('[data-line="stale"]')).to_be_visible()
    sent, shown = preview(page, piece)
    assert "brief" not in sent["values"] and "brief" not in sent["leave_out"], sent
    assert sent["seat"] == "planner", sent
    expect(shown.locator('[data-field="argv"]')).to_contain_text(SEAT_BRIEF)
    # Text in the box goes in its place.
    piece.locator("textarea").fill(BRIEF)
    expect(line(piece)).to_have_text(
        re.compile(r"^The text in the box is sent in place of seat planner's brief\s*Don't send it$"))
    piece.locator("textarea").fill("")
    shown.locator('[data-line="stale"]').wait_for(state="detached")
    shown.locator('button[data-action="launch"]').click()
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Started headless · "))
    expect(piece.locator('.said [data-line="started"]')).to_have_text(
        kit.started_line(shell, ui_times, "Started headless"))
    ui_times.check(piece)
    ran(harness, SEAT_BRIEF)
    # Taken back, the brief is left out again.
    line(piece).get_by_role("button", name="Don't send it").click()
    assert "brief" in press(page, piece)["leave_out"]


def test_the_preview_fits_a_phone_wide_page(page, ui_times, ui_width_check):
    page.set_viewport_size({"width": 390, "height": 844})
    piece = kit.open_home(page)
    piece.locator("textarea").fill(BRIEF)
    pick_run(piece, "Your terminal")
    menu = open_run(piece)
    found = menu.bounding_box()
    assert found["x"] >= 0 and found["x"] + found["width"] <= 390, found
    page.keyboard.press("Escape")
    _, shown = preview(page, piece)
    expect(shown.locator('[data-copy="preview"]')).to_be_visible()
    ui_width_check(page, width=390)
    box = piece.locator(".box").bounding_box()
    held = shown.bounding_box()
    assert held["y"] > box["y"] + box["height"] and held["x"] + held["width"] <= 390, (box, held)
    ui_times.check(piece)


# --- the small install ----------------------------------------------------------------------

def test_on_the_small_install_preview_and_the_defaults_brief_work_as_on_the_full_one(
        small_page, small_shell, harness, ui_times, ui_width_check):
    page = small_page
    piece = kit.open_home(page)
    expect(piece.locator(".split .go")).to_have_text("Copy command")
    expect(line(piece)).to_have_text(re.compile(r"^Your \[defaults\]' brief is not sent\s*Send it too$"))
    _, shown = preview(page, piece)
    expect(shown).to_have_attribute("data-target", "terminal")
    expect(shown.locator('[data-copy="preview"]')).to_have_text(re.compile(r"^moxi launcher run "))
    line(piece).get_by_role("button", name="Send it too").click()
    pick_run(piece, "Headless")
    _, shown = preview(page, piece)
    expect(shown.locator('[data-field="argv"]')).to_contain_text(DEFAULT_BRIEF)
    shown.locator('button[data-action="launch"]').click()
    expect(piece.locator('.said [data-line="started"]')).to_have_text(re.compile(r"^Started headless · "))
    expect(piece.locator('.said [data-line="started"]')).to_have_text(
        kit.started_line(small_shell, ui_times, "Started headless"))
    ui_times.check(piece)
    ran(harness, DEFAULT_BRIEF)
    page.set_viewport_size({"width": 390, "height": 844})
    piece.locator("textarea").fill(BRIEF)
    _, shown = preview(page, piece)
    ui_width_check(page, width=390)
