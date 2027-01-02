"""A running session's title on Home in a browser, through a real shell that starts the
launcher's real page server: `Rename` beside a session's name on its tool box's line opens
a field in the name's place, and Enter keeps the title, which then names the session on its
line and on its Launches row, for a Claude Code and a Codex session alike, and still does
after a reload; Escape leaves the field with nothing kept; an empty title gives the session
its name back; `Rename` takes its room before it shows, so nothing on the line moves; and a
title of the full length, with the field open, cuts off nothing at any width, light and
dark, and renders whole.

The sessions are slot launches whose process is this test's own, as in
`test_browser_tools.py`, whose seeding and lookups this file reuses.
"""

from __future__ import annotations

import sys

import pytest
from playwright.sync_api import expect

import launcher_page_kit as kit
from moxi_launcher import names, store
from test_browser_tools import DESK, PHONE, WIDE, Seeded, _box, _count, _home, _lines, _open, _tools
from test_browser_tools import ui_shell_options  # noqa: F401 -- the shell with peer's site

browser = pytest.importorskip("moxi_ui.testing.browser", reason="ui is not installed")

pytestmark = [pytest.mark.browser, pytest.mark.timeout(240, method="thread"),
              pytest.mark.skipif(sys.platform == "win32",
                                 reason="a launch's process is read through the process table")]

#: A title of the full length the page server keeps.
LONG = ("billing export retry " * 4)[:names.TITLE_MAX_CHARS - 1] + "z"
#: The name a line shows for the launch `20261225-2010-plan` while it has no title. It is
#: written here, not read off the page with `inner_text`: Home hides a section until its
#: first reads are in, and hidden text reads as empty.
SHOWN = "plan"
#: The widest desk window the render looks at.
FULL = {"width": 1920, "height": 1080}


@pytest.fixture
def seeded(ui_shell):
    made = Seeded(ui_shell)
    try:
        yield made
    finally:
        made.close()


def _line(page, harness: str, request_id: str):
    return _box(page, harness).locator(f"li[data-request='{request_id}']")


def _launch(page, request_id: str):
    return _home(page).locator(f"moxi-launcher-launches li[data-request='{request_id}'] .name")


def _rename(page, harness: str, request_id: str, title: str) -> None:
    """Opens the line's field through `Rename`, types `title` and keeps it with Enter."""
    line = _line(page, harness, request_id)
    line.hover()
    line.locator("button.rename").click()
    field = line.locator("input.title-field")
    expect(field).to_be_focused()
    field.fill(title)
    field.press("Enter")
    expect(field).to_have_count(0)


def _kept(shell, request_id: str) -> str | None:
    with kit.launch_log(shell) as conn:
        return store.get(conn, request_id).title


def test_a_title_kept_on_a_claude_and_a_codex_line_names_both_rows_after_a_reload(
        ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    codex, _ = seeded.run("codex", name="queue-lead", model="gpt-5.6-sol", slot=5)
    _count(ui_shell, 2)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _rename(page, "claude", claude, "  billing export  ")
    _rename(page, "codex", codex, "queue keeper")
    for _ in range(2):
        expect(_line(page, "claude", claude).locator(".n a")).to_have_text("billing export")
        expect(_line(page, "codex", codex).locator(".n a")).to_have_text("queue keeper")
        expect(_tools(page).locator("[data-line='title-save']")).to_have_count(0)
        page.reload()
        _open(page)
    assert _kept(ui_shell, claude) == "billing export"
    assert _kept(ui_shell, codex) == "queue keeper"
    # Ended, each is named by its title on its Launches row, the tooltip keeping the
    # launch's own name, before a reload and after.
    kit.end(ui_shell, claude, codex)
    _count(ui_shell, 0)
    for _ in range(2):
        expect(_launch(page, claude)).to_have_text("billing export")
        expect(_launch(page, codex)).to_have_text("queue keeper")
        expect(_launch(page, claude)).to_have_attribute("title", f"20261225-2010-plan · launch {claude}")
        page.reload()
        expect(_home(page).locator("moxi-launcher-launches")).to_be_attached()


def test_an_empty_title_gives_the_name_back_and_escape_keeps_nothing(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    line = _line(page, "claude", claude)
    expect(line.locator(".n a")).to_have_text(SHOWN)
    _rename(page, "claude", claude, "billing export")
    expect(line.locator(".n a")).to_have_text("billing export")
    _rename(page, "claude", claude, "   ")
    expect(line.locator(".n a")).to_have_text(SHOWN)
    assert _kept(ui_shell, claude) is None
    line.hover()
    line.locator("button.rename").click()
    field = line.locator("input.title-field")
    field.fill("not kept")
    expect(line.locator(".count")).to_contain_text(f"8/{names.TITLE_MAX_CHARS}")
    field.press("Escape")
    expect(field).to_have_count(0)
    expect(line.locator("button.rename")).to_be_focused()
    expect(line.locator(".n a")).to_have_text(SHOWN)
    assert _kept(ui_shell, claude) is None


def test_rename_keeps_emoji_sequences(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    title = "🇨🇦 👨‍👩‍👧‍👦 ✈️"
    _rename(page, "claude", claude, title)
    expect(_line(page, "claude", claude).locator(".n a")).to_have_text(title)
    assert _kept(ui_shell, claude) == title


def test_rename_keeps_the_tags_in_englands_flag(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    flag = "🏴\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f"
    _rename(page, "claude", claude, flag)
    expect(_line(page, "claude", claude).locator(".n a")).to_have_text(flag)
    assert _kept(ui_shell, claude) == flag


def test_rename_with_only_invisible_characters_gives_the_name_back(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    line = _line(page, "claude", claude)
    expect(line.locator(".n a")).to_have_text(SHOWN)
    _rename(page, "claude", claude, "Kept title")
    expect(line.locator(".n a")).to_have_text("Kept title")
    _rename(page, "claude", claude, "\u200d")
    expect(line.locator(".n a")).to_have_text(SHOWN)
    assert _kept(ui_shell, claude) is None


def test_rename_shows_the_refusal_for_directional_formatting(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _rename(page, "claude", claude, "Kept title")
    line = _line(page, "claude", claude)
    expect(line.locator(".n a")).to_have_text("Kept title")
    for title in ("a\u202eb", "\u2066"):
        _rename(page, "claude", claude, title)
        expect(line.get_by_role("alert")).to_have_text(
            "Remove directional formatting characters from the title.")
        expect(line.locator(".n a")).to_have_text("Kept title")
        assert _kept(ui_shell, claude) == "Kept title"


def test_rename_shows_the_servers_refusal_for_an_unpaired_surrogate(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _rename(page, "claude", claude, "Kept title")
    line = _line(page, "claude", claude)
    expect(line.locator(".n a")).to_have_text("Kept title")
    line.hover()
    line.get_by_role("button", name="Rename Kept title").click()
    field = line.get_by_role("textbox", name="Title for Kept title")
    expect(field).to_be_focused()
    # Create the lone UTF-16 unit in the page so Playwright's transport does not replace it.
    field.evaluate(r"field => { field.value = '\ud800'; field.dispatchEvent(new Event('input')); }")
    with page.expect_response("**/api/title") as response:
        field.press("Enter")
    refusal = response.value.json()["refused"]
    assert refusal["code"] == "bad-title"
    assert refusal["problem"] == "A title must use valid Unicode text."
    expect(line.get_by_role("alert")).to_have_text(refusal["problem"])
    expect(line.locator(".n a")).to_have_text("Kept title")
    assert _kept(ui_shell, claude) == "Kept title"


def test_rename_shows_the_refusal_for_a_control_or_line_separator(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _rename(page, "claude", claude, "Kept title")
    line = _line(page, "claude", claude)
    expect(line.locator(".n a")).to_have_text("Kept title")
    for title in ("a\x07b", "a\u2028b"):
        line.hover()
        line.get_by_role("button", name="Rename Kept title").click()
        field = line.get_by_role("textbox", name="Title for Kept title")
        expect(field).to_be_focused()
        # Set in the page: Playwright's `fill` drops a control character in Firefox, so
        # the page would never see it.
        field.evaluate("(field, title) => { field.value = title; "
                       "field.dispatchEvent(new Event('input')); }", title)
        assert field.input_value() == title
        field.press("Enter")
        expect(field).to_have_count(0)
        expect(line.get_by_role("alert")).to_have_text(
            "Use one line of text without control characters.")
        expect(line.locator(".n a")).to_have_text("Kept title")
        assert _kept(ui_shell, claude) == "Kept title"


# Hover can scroll the row into view, so measure positions from the row's own origin.
_BOXES = """li => {
  const row = li.getBoundingClientRect();
  const boxes = [...li.querySelectorAll(':scope > span, button.rename')].map((element) => {
    const box = element.getBoundingClientRect();
    return [Math.round(box.left - row.left), Math.round(box.top - row.top),
            Math.round(box.width), Math.round(box.height)];
  });
  return {size: [Math.round(row.width), Math.round(row.height)], boxes};
}"""


def test_rename_takes_its_room_before_it_shows_so_nothing_moves(ui_shell, ui_contexts, seeded):
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=3)
    _count(ui_shell, 1)
    page = ui_contexts(ui_shell, viewport=DESK).pages[0]
    _open(page)
    line = _line(page, "claude", claude)
    page.mouse.move(0, 0)
    expect(line.locator("button.rename")).to_have_css("opacity", "0")
    before = line.evaluate(_BOXES)
    line.hover()
    expect(line.locator("button.rename")).to_have_css("opacity", "1")
    assert line.evaluate(_BOXES) == before


@pytest.mark.render
def test_a_full_length_title_with_the_field_open_cuts_nothing_and_renders_whole(
        ui_shell, ui_contexts, ui_render, seeded):
    ended, _ = seeded.run("claude", name="20261225-1900-plan", slot=3)
    claude, _ = seeded.run("claude", name="20261225-2010-plan", slot=4)
    codex, _ = seeded.run("codex", name="queue-lead", model="gpt-5.6-sol", slot=5)
    _count(ui_shell, 3)
    page = ui_contexts(ui_shell, viewport=WIDE).pages[0]
    _open(page)
    _rename(page, "claude", ended, LONG)
    _rename(page, "claude", claude, LONG)
    expect(_line(page, "claude", claude).locator(".n a")).to_have_text(LONG)
    kit.end(ui_shell, ended)
    _count(ui_shell, 2)
    page.close()
    for scheme in ("light", "dark"):
        for size in (PHONE, DESK, WIDE, FULL):
            page = ui_contexts(ui_shell, viewport=size, color_scheme=scheme).pages[0]
            _open(page)
            expect(_line(page, "claude", claude).locator(".n a")).to_have_text(LONG)
            expect(_launch(page, ended)).to_have_text(LONG)
            browser.check_clipped(page, widths=[size["width"]], toggle_band=False)
            line = _line(page, "codex", codex)
            line.hover()
            line.locator("button.rename").click()
            line.locator("input.title-field").fill(LONG)
            expect(line.locator(".count")).to_contain_text(f"{len(LONG)}/{names.TITLE_MAX_CHARS}")
            browser.check_clipped(page, widths=[size["width"]], toggle_band=False)
            expect(_lines(page, "claude")).to_have_count(1)
            if scheme == "light" and size is WIDE:
                # Home under an address of its own, beside the other pictures of Home.
                ui_render(page, module="ui", route="#titles", fixed_text=True)
            page.close()
