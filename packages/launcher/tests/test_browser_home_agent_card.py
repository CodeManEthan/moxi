"""The card on top of Options in Home's launch box, in a browser, through a real shell that
starts the launcher's real page server: a pick of an agent in the box's menu shows what it
brings (its model, permissions, tools and skills, as the launch takes them), with Edit, Use
no preset and its helpers, and opens Options where the window has room beside Home's column.

The shell runs a fake `claude` and `codex` first on its `PATH`, and the fake slots in slots'
place, so no launch starts a real session.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import presets

pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(120, method="thread"),
              pytest.mark.skipif(not sys.platform.startswith("linux"),
                                 reason="the card is checked in a browser on Linux")]

PREVIEW = "/m/launcher/api/preview"
CHILD = "watch"

PRESETS = f"""\
[seat.planner]
harness = "claude"
identity = "planner"
project = "proj-a"
model = "opus"
permission_mode = "acceptEdits"
skills = ["review", "commit"]

[seat.planner.child.{CHILD}]

[seat.coder]
harness = "codex"
identity = "coder"
project = "proj-a"
model = "gpt-5"
sandbox = "read-only"

[seat.runner]
harness = "pi"
identity = "runner"
project = "proj-a"
tool_limit = "read-only"

[seat.broken]
harness = "claude"
identity = "broken"
project = "proj-a"
permission_mode = "nope"

[child.{CHILD}]
start = "fork"
route = "session"
target = ["slot", "headless"]
trigger = "prompt-submit"
hold = "until-report"
delivery = "with-prompt"
lifetime = "until-report"
brief = "Look into the prompt."

[child.{CHILD}.report]
to = "parent"
"""


@pytest.fixture(scope="module")
def harness(tmp_path_factory):
    return kit.Harness(tmp_path_factory.mktemp("fake-harness"))


@pytest.fixture(scope="module")
def shell(ui_shells, tmp_path_factory, harness):
    fake = kit.FakeSlots(tmp_path_factory.mktemp("fake-slots"))
    fake.script(placed=2, slots=kit.free(2))
    with kit.first_on_path(harness.bin):
        shell = ui_shells(**fake.options())
    where = Path(shell.env["HOME"]) / "work" / "proj-a"
    where.mkdir(parents=True, exist_ok=True)
    done = shell.moxi("projects", "add", "proj-a", "--root", str(where))
    assert done.returncode == 0, done.stdout + done.stderr
    kit.place(shell, "card-place", cwd=str(where), project_key="proj-a", at="2098-01-01T09:00:00.000000Z")
    file = presets.path(env=shell.env)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(PRESETS)
    return shell


@pytest.fixture
def page(shell, ui_contexts):
    page = ui_contexts(shell).pages[0]
    page.set_viewport_size({"width": 1280, "height": 900})
    return page


def panel(piece):
    return piece.locator("aside[data-panel]")


def card(piece):
    return panel(piece).locator("section.card")


def rows(piece) -> dict[str, str]:
    """The card's rows, label to words."""
    found = {}
    for row in card(piece).locator("[data-card-row]").all():
        found[row.locator(".k").inner_text()] = row.locator(".v").inner_text()
    return found


def preview(page, piece) -> tuple[dict, str]:
    """The request the menu's Preview sends, and the command line the preview shows."""
    piece.locator(".more").click()
    with page.expect_request(lambda request: request.url.endswith(PREVIEW)) as sent:
        piece.locator('[data-menu="run"] [data-act="preview"]').click()
    shown = piece.locator(".preview")
    expect(shown).to_be_visible()
    return json.loads(sent.value.post_data), shown.inner_text()


def test_a_seat_of_claude_code_has_its_model_permissions_tools_and_skills_as_the_launch_takes_them(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    # At 1280 px the pick opens Options, the caret stays in the box, and the card is on top.
    expect(panel(piece)).to_be_visible()
    expect(piece.locator("textarea")).to_be_focused()
    region = page.get_by_role("region", name="Agent planner")
    expect(region).to_be_visible()
    expect(card(piece).locator("h3")).to_have_text("planner")
    expect(card(piece).locator('[data-card="state"]')).to_have_text("not running")
    expect(region.get_by_role("button", name="Edit planner")).to_be_visible()
    expect(region.get_by_role("button", name="Use no preset")).to_be_visible()
    expect(piece.get_by_role("button", name=re.compile(r"^Options, planner$"))).to_be_visible()
    assert rows(piece) == {"Model": "opus", "Permissions": "Edits without asking", "Tools": "All tools",
                           "Skills": "review, commit"}
    # The chips say the same words.
    expect(piece.locator('[data-chip="perm"] button')).to_contain_text("Edits without asking")
    expect(piece.locator('[data-chip="tools"] button')).to_contain_text("All tools")
    sent, shown = preview(page, piece)
    assert sent["seat"] == "planner", sent
    assert "--model opus" in shown and "--permission-mode acceptEdits" in shown, shown
    # Its helper.
    expect(card(piece).locator(f'[data-helper="{CHILD}"]')).to_be_visible()


def test_a_seat_of_codex_has_no_tools_row_and_its_sandbox_is_said(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "coder")
    expect(card(piece)).to_be_visible()
    found = rows(piece)
    assert found == {"Model": "gpt-5", "Permissions": found["Permissions"], "Skills": "All skills"}, found
    assert found["Permissions"].lower().endswith("only reads"), found
    # The chip says the same words.
    expect(piece.locator('[data-chip="perm"] button')).to_have_text(re.compile("^" + re.escape(found["Permissions"])))
    sent, shown = preview(page, piece)
    assert sent["seat"] == "coder", sent
    assert "gpt-5" in shown and "read-only" in shown, shown


def test_a_seat_of_pi_has_no_permissions_and_no_skills_row(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "runner")
    expect(card(piece)).to_be_visible()
    found = rows(piece)
    assert "Permissions" not in found and "Skills" not in found, found
    assert found["Tools"] == "Read-only", found
    sent, _ = preview(page, piece)
    assert sent["seat"] == "runner", sent


def test_edit_opens_the_presets_sheet_and_use_no_preset_takes_it_off(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    card(piece).get_by_role("button", name="Edit planner").click()
    expect(piece.locator("[data-sheet]").first).to_be_visible()
    page.keyboard.press("Escape")
    kit.pick_in_box(piece, "coder")
    expect(panel(piece)).to_be_visible()
    card(piece).get_by_role("button", name="Use no preset").click()
    expect(piece.locator('[data-item="seat-preset"] button.pre')).to_have_text("none▾")
    sent, _ = preview(page, piece)
    assert "seat" not in sent and "project_preset" not in sent, sent


def test_a_helpers_edit_opens_its_sheet_and_a_press_on_a_row_opens_its_group(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    card(piece).locator('[data-card-row="permissions"]').click()
    expect(panel(piece).locator('button.cat[data-group="access"]')).to_have_attribute("aria-expanded", "true")
    card(piece).locator('[data-card-row="skills"]').click()
    expect(panel(piece).locator('button.cat[data-group="tools"]')).to_have_attribute("aria-expanded", "true")
    card(piece).get_by_role("button", name=f"Edit {CHILD}").click()
    expect(piece.locator("[data-sheet='child']")).to_be_visible()


def test_a_preset_that_needs_a_fix_says_what_to_fix(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "broken")
    fix = card(piece).locator('[data-card="fix"]')
    expect(fix.first).to_be_visible()
    expect(fix.first).to_contain_text("nope")
    expect(card(piece).get_by_role("button", name="Use no preset")).to_be_visible()


@pytest.mark.parametrize(("width", "opens"), [(1100, True), (1099, False)])
def test_a_pick_opens_options_from_1100_px_and_the_box_lies_clear_of_it(page, width, opens):
    page.set_viewport_size({"width": width, "height": 900})
    kit.close_home_left(page)
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    expect(piece.locator("textarea")).to_be_focused()
    if not opens:
        expect(panel(piece)).to_have_count(0)
        piece.get_by_role("button", name=re.compile(r"^Options")).click()
        expect(card(piece)).to_be_visible()
        return
    expect(panel(piece)).to_be_visible()
    side = panel(piece).bounding_box()
    box = piece.locator(".box").bounding_box()
    assert box["x"] + box["width"] <= side["x"] + 1, (box, side)


def test_options_closed_after_a_pick_stays_closed_until_another_agent_is_picked(page):
    piece = kit.open_home(page)
    kit.pick_in_box(piece, "planner")
    expect(panel(piece)).to_be_visible()
    panel(piece).get_by_role("button", name="Close").click()
    kit.pick_in_box(piece, "planner")
    expect(panel(piece)).to_have_count(0)
    kit.pick_in_box(piece, "coder")
    expect(panel(piece)).to_be_visible()

